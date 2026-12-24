"""Signup, login, profile and address routes."""
import secrets
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.api.schemas import (AddressIn, AddressOut, AddressPatch, LoginIn, ProfilePatch,
                             SignupIn, TokenOut, UserOut)
from app.auth.deps import get_current_user
from app.auth.security import create_access_token, hash_password, verify_password
from app.db import get_db
from app.models import Address, User
from app.users import (AddressOutsideCity, EmailTaken, add_address, create_user,
                       resolve_coords, set_default_address)

router = APIRouter(prefix="/api", tags=["auth"])

@lru_cache
def _dummy_hash() -> str:
    """Hash of a random password. Login checks it when the email is unknown, so the response
    takes the same time either way and timing does not reveal which emails are registered."""
    return hash_password(secrets.token_urlsafe(16))


def _token_response(user: User) -> TokenOut:
    token, expires_in = create_access_token(user.id)
    return TokenOut(access_token=token, expires_in=expires_in, user=UserOut.model_validate(user))


@router.post("/auth/signup", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
def signup(body: SignupIn, db: Session = Depends(get_db)) -> TokenOut:
    try:
        user = create_user(db, email=body.email, password=body.password, name=body.name,
                           diet=body.diet.value, allergens=body.allergens,
                           default_budget=body.default_budget)
        if body.address:
            a = body.address
            add_address(db, user, label=a.label, line1=a.line1, city=a.city,
                        lat=a.lat, lng=a.lng, is_default=True)
        db.commit()
    except (EmailTaken, IntegrityError):  # IntegrityError: two signups racing
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "an account with this email already exists")
    except AddressOutsideCity as e:
        db.rollback()
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e))
    db.refresh(user)
    return _token_response(user)


@router.post("/auth/login", response_model=TokenOut)
def login(body: LoginIn, db: Session = Depends(get_db)) -> TokenOut:
    user = db.scalar(select(User).options(selectinload(User.addresses))
                     .where(User.email == body.email.strip().lower()))
    ok = verify_password(body.password, user.password_hash if user else _dummy_hash())
    if not user or not ok:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid email or password")
    return _token_response(user)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> User:
    return user


@router.patch("/me", response_model=UserOut)
def update_me(body: ProfilePatch, user: User = Depends(get_current_user),
              db: Session = Depends(get_db)) -> User:
    if body.name is not None:
        user.name = body.name
    if body.diet is not None:
        user.diet = body.diet.value
    if body.allergens is not None:
        user.allergens = body.allergens
    if body.clear_default_budget:
        user.default_budget = None
    elif body.default_budget is not None:
        user.default_budget = body.default_budget
    db.commit()
    return user


# ---- addresses --------------------------------------------------------------------------

def _own_address(user: User, address_id: int) -> Address:
    # Per-user isolation: only look inside this user's own addresses.
    for a in user.addresses:
        if a.id == address_id:
            return a
    raise HTTPException(status.HTTP_404_NOT_FOUND, "address not found")


@router.get("/me/addresses", response_model=list[AddressOut])
def list_addresses(user: User = Depends(get_current_user)) -> list[Address]:
    return user.addresses


@router.post("/me/addresses", response_model=AddressOut, status_code=status.HTTP_201_CREATED)
def create_address(body: AddressIn, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)) -> Address:
    try:
        addr = add_address(db, user, label=body.label, line1=body.line1, city=body.city,
                           lat=body.lat, lng=body.lng, is_default=body.is_default)
    except AddressOutsideCity as e:
        db.rollback()
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e))
    db.commit()
    return addr


@router.patch("/me/addresses/{address_id}", response_model=AddressOut)
def update_address(address_id: int, body: AddressPatch, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)) -> Address:
    addr = _own_address(user, address_id)
    if body.label is not None:
        addr.label = body.label
    if body.line1 is not None:
        addr.line1 = body.line1
    if body.city is not None or body.lat is not None or body.lng is not None:
        city = body.city or addr.city
        # Changing city without new coordinates moves the pin to that city's centre.
        lat = body.lat if body.lat is not None else (None if body.city else addr.lat)
        lng = body.lng if body.lng is not None else (None if body.city else addr.lng)
        try:
            addr.lat, addr.lng = resolve_coords(city, lat, lng)
        except AddressOutsideCity as e:
            db.rollback()
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e))
        addr.city = city
    if body.is_default:
        set_default_address(db, user, addr)
    db.commit()
    return addr


@router.delete("/me/addresses/{address_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_address(address_id: int, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)) -> Response:
    addr = _own_address(user, address_id)
    was_default = addr.is_default
    user.addresses.remove(addr)
    db.flush()
    if was_default and user.addresses:
        set_default_address(db, user, user.addresses[0])
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
