"""REST routes for group orders. Host routes need the user's bearer token; friend routes need the link
token (in the path) and, to add dishes, the member token returned by /join (as the bearer token)."""
from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, BeforeValidator, Field

from app.api.commerce import DB, CurrentUser
from app.api.schemas import AllergenList, DietField
from app.commerce import groups
from app.commerce.groups import MAX_ITEM_QTY, GroupDish, GroupOut, HostGroupOut
from app.commerce.schemas import CartOut

router = APIRouter(prefix="/api/groups", tags=["groups"])
Member = Annotated[HTTPAuthorizationCredentials, Depends(HTTPBearer())]


class JoinIn(BaseModel):
    name: Annotated[str, BeforeValidator(lambda v: " ".join(str(v).split())), Field(min_length=1, max_length=40)]
    diet: DietField
    allergens: AllergenList = []


class JoinOut(BaseModel):
    member_id: int
    member_token: str


class ItemIn(BaseModel):
    dish_id: str = Field(..., max_length=10)
    quantity: int = Field(..., ge=0, le=MAX_ITEM_QTY)


@router.post("", response_model=HostGroupOut, status_code=status.HTTP_201_CREATED)
def create(user: CurrentUser, db: DB) -> HostGroupOut:
    return groups.create_group(db, user)


@router.get("/mine", response_model=HostGroupOut | None)
def mine(user: CurrentUser, db: DB) -> HostGroupOut | None:
    return groups.my_group(db, user)


@router.post("/mine/checkout", response_model=CartOut)
def checkout(user: CurrentUser, db: DB) -> CartOut:
    return groups.checkout(db, user)


@router.delete("/mine", status_code=status.HTTP_204_NO_CONTENT)
def cancel(user: CurrentUser, db: DB) -> None:
    groups.cancel_group(db, user)


@router.get("/{token}", response_model=GroupOut)
def view(token: str, db: DB) -> GroupOut:
    return groups.public_view(db, token)


@router.post("/{token}/join", response_model=JoinOut, status_code=status.HTTP_201_CREATED)
def join(token: str, body: JoinIn, db: DB) -> JoinOut:
    member_id, secret = groups.join(db, token, name=body.name, diet=body.diet.value, allergens=body.allergens)
    return JoinOut(member_id=member_id, member_token=secret)


@router.get("/{token}/menu", response_model=list[GroupDish])
def menu(token: str, member: Member, db: DB) -> list[GroupDish]:
    return groups.menu(db, token, member.credentials)


@router.put("/{token}/items", response_model=GroupOut)
def set_item(token: str, body: ItemIn, member: Member, db: DB) -> GroupOut:
    return groups.set_item(db, token, member.credentials, body.dish_id.strip().upper(), body.quantity)
