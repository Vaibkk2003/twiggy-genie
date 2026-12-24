"""User/address business logic, shared by signup, the eval-token endpoint and profile edits."""
import math

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.security import hash_password
from app.domain import CITY_CENTERS
from app.models import Address, User

MAX_KM_FROM_CITY_CENTRE = 60  # addresses must be inside a city we serve


class EmailTaken(Exception):
    pass


class AddressOutsideCity(ValueError):
    pass


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def resolve_coords(city: str, lat: float | None, lng: float | None) -> tuple[float, float]:
    """Use given coordinates (if inside the city) or fall back to the city centre."""
    clat, clng = CITY_CENTERS[city]
    if lat is None or lng is None:
        return clat, clng
    if haversine_km(lat, lng, clat, clng) > MAX_KM_FROM_CITY_CENTRE:
        raise AddressOutsideCity(f"coordinates are not within {MAX_KM_FROM_CITY_CENTRE} km of {city}")
    return lat, lng


def add_address(db: Session, user: User, *, label: str, line1: str, city: str,
                lat: float | None, lng: float | None, is_default: bool) -> Address:
    lat, lng = resolve_coords(city, lat, lng)
    make_default = is_default or not user.addresses  # first address is always default
    if make_default:
        for a in user.addresses:
            a.is_default = False
        db.flush()  # clear old default before inserting (unique partial index)
    addr = Address(label=label, line1=line1, city=city, lat=lat, lng=lng, is_default=make_default)
    user.addresses.append(addr)
    db.flush()
    return addr


def set_default_address(db: Session, user: User, addr: Address) -> None:
    for a in user.addresses:
        a.is_default = False
    db.flush()
    addr.is_default = True
    db.flush()


def create_user(db: Session, *, email: str, password: str, name: str, diet: str,
                allergens: list[str], default_budget: int | None, is_eval: bool = False) -> User:
    email = email.strip().lower()
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise EmailTaken(email)
    user = User(email=email, password_hash=hash_password(password), name=name,
                diet=diet, allergens=allergens, default_budget=default_budget, is_eval=is_eval)
    db.add(user)
    db.flush()  # assigns user.id
    return user
