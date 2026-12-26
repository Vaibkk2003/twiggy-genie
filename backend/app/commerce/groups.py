"""Group orders: friends add dishes through a share link, the host orders.

  host: create_group (from their cart's restaurant) -> share link -> checkout (closes the group and copies
        everyone's dishes into the host's cart) -> the normal preview / confirm / place flow.
  friend: join (name, diet, allergens; no account) -> member token -> set_item.

Safety: a dish must be safe for the friend who picks it AND for the host's profile, because the order is
the host's and place_order checks it against the host. Friends see only the host's first name: not the
address, diet or allergies. Friends' names are untrusted text and are never sent to the model.
"""
import hashlib
import secrets
from datetime import timedelta

from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload

from app.commerce import clock
from app.commerce.cart import MAX_QTY, cart_items, dish_violations, view_cart
from app.commerce.errors import CommerceError
from app.commerce.safety import check_dish
from app.commerce.schemas import CartOut
from app.models import CartItem, Dish, GroupItem, GroupMember, GroupOrder, User

LINK_TTL = timedelta(hours=3)
KEEP_CLOSED = timedelta(hours=12)  # how long the host still sees "who ordered what"
MAX_MEMBERS = 20
MAX_ITEM_QTY = 10


class GroupItemOut(BaseModel):
    dish_id: str
    name: str
    veg_type: str
    price: int
    quantity: int
    line_total: int


class GroupMemberOut(BaseModel):
    id: int
    name: str
    items: list[GroupItemOut]
    subtotal: int


class GroupOut(BaseModel):
    status: str = Field(description="open | closed | cancelled | expired")
    host_name: str
    restaurant_name: str
    expires_at: str
    members: list[GroupMemberOut]
    total: int = Field(description="friends' items only, rupees")


class HostGroupOut(GroupOut):
    token: str


class GroupDish(BaseModel):
    id: str
    name: str
    veg_type: str
    spice_level: int
    allergens: list[str]
    price: int
    rating: float
    allowed: bool
    reason: str | None = None


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _status(g: GroupOrder) -> str:
    return "expired" if g.status == "open" and clock.now() >= g.expires_at else g.status


def _out(g: GroupOrder) -> GroupOut:
    members = []
    for m in g.members:
        items = [GroupItemOut(dish_id=i.dish_id, name=i.dish.name, veg_type=i.dish.veg_type, price=i.dish.price,
                              quantity=i.quantity, line_total=i.dish.price * i.quantity) for i in m.items]
        members.append(GroupMemberOut(id=m.id, name=m.name, items=items, subtotal=sum(i.line_total for i in items)))
    return GroupOut(status=_status(g), host_name="Your friend" if g.host.is_eval else g.host.name.split()[0],
                    restaurant_name=g.restaurant.name, expires_at=g.expires_at.isoformat(),
                    members=members, total=sum(m.subtotal for m in members))


def _load(db: Session, *where) -> GroupOrder | None:
    return db.scalar(select(GroupOrder).where(*where).order_by(GroupOrder.id.desc()).limit(1).options(
        selectinload(GroupOrder.host), selectinload(GroupOrder.restaurant),
        selectinload(GroupOrder.members).selectinload(GroupMember.items).selectinload(GroupItem.dish),
    ).execution_options(populate_existing=True))


def _by_token(db: Session, token: str) -> GroupOrder:
    g = _load(db, GroupOrder.token == token)
    if g is None:
        raise CommerceError("NOT_FOUND", "this group order link is not valid")
    return g


def _lock_open(db: Session, group_id: int) -> None:
    """Lock the group row, so nobody can add a dish while the host is checking out."""
    g = db.scalar(select(GroupOrder).where(GroupOrder.id == group_id).with_for_update()
                  .execution_options(populate_existing=True))
    if g is None or _status(g) != "open":
        raise CommerceError("GROUP_CLOSED", "this group order is no longer open")


# ---- host ----------------------------------------------------------------------------------------
def my_group(db: Session, host: User) -> HostGroupOut | None:
    g = _load(db, GroupOrder.host_user_id == host.id)
    if g is None or _status(g) in ("cancelled", "expired") or clock.now() - g.created_at > KEEP_CLOSED:
        return None
    return HostGroupOut(**_out(g).model_dump(), token=g.token)


def create_group(db: Session, host: User) -> HostGroupOut:
    items = cart_items(db, host)
    if not items:
        raise CommerceError("CART_EMPTY", "add a dish first: the group orders from the same restaurant")
    rest = items[0].dish.restaurant
    if not rest.is_open:
        raise CommerceError("RESTAURANT_CLOSED", f"{rest.name} is closed and cannot take orders")
    now = clock.now()
    db.execute(update(GroupOrder).where(GroupOrder.host_user_id == host.id, GroupOrder.status == "open")
               .values(status="cancelled"))  # one live link per host
    g = GroupOrder(token=secrets.token_urlsafe(24), host_user_id=host.id, restaurant_id=rest.id,
                   status="open", created_at=now, expires_at=now + LINK_TTL)
    db.add(g)
    db.commit()
    return my_group(db, host)


def cancel_group(db: Session, host: User) -> None:
    db.execute(update(GroupOrder).where(GroupOrder.host_user_id == host.id, GroupOrder.status == "open")
               .values(status="cancelled"))
    db.commit()


def checkout(db: Session, host: User) -> CartOut:
    """Close the group and add everyone's dishes to the host's cart, all or nothing. Places no order."""
    g = _load(db, GroupOrder.host_user_id == host.id, GroupOrder.status == "open")
    if g is None:
        raise CommerceError("GROUP_CLOSED", "you have no open group order")
    _lock_open(db, g.id)
    g = _load(db, GroupOrder.id == g.id)  # re-read now that no friend can change it
    cart = {i.dish_id: i for i in cart_items(db, host, lock=True)}
    if any(i.dish.restaurant_id != g.restaurant_id for i in cart.values()):
        raise CommerceError("DIFFERENT_RESTAURANT",
                            f"your cart now has another restaurant's dishes; clear it to bring in the {g.restaurant.name} group order")
    if not g.restaurant.is_open:
        raise CommerceError("RESTAURANT_CLOSED", f"{g.restaurant.name} is closed and cannot take orders")
    wanted: dict[str, tuple[Dish, int]] = {}
    for m in g.members:
        for i in m.items:
            wanted[i.dish_id] = (i.dish, wanted.get(i.dish_id, (i.dish, 0))[1] + i.quantity)
    if not wanted:
        raise CommerceError("CART_EMPTY", "nobody has added a dish yet")
    problems = [v.detail for dish, _ in wanted.values() for v in dish_violations(host, dish)]
    if problems:  # the host edited their profile after friends picked
        raise CommerceError("UNSAFE_DISH", "some dishes conflict with your diet/allergens: " + "; ".join(problems))
    for dish_id, (dish, qty) in wanted.items():
        total = qty + (cart[dish_id].quantity if dish_id in cart else 0)
        if total > MAX_QTY:
            raise CommerceError("QUANTITY_INVALID", f"at most {MAX_QTY} of one dish per order ({dish.name})")
        if dish_id in cart:
            cart[dish_id].quantity = total
        else:
            db.add(CartItem(user_id=host.id, dish_id=dish_id, quantity=total))
    g.status = "closed"
    db.commit()
    return view_cart(db, host)


# ---- friends -------------------------------------------------------------------------------------
def public_view(db: Session, token: str) -> GroupOut:
    return _out(_by_token(db, token))


def join(db: Session, token: str, *, name: str, diet: str, allergens: list[str]) -> tuple[int, str]:
    g = _by_token(db, token)
    _lock_open(db, g.id)
    if db.scalar(select(func.count()).where(GroupMember.group_id == g.id)) >= MAX_MEMBERS:
        raise CommerceError("GROUP_FULL", f"a group order can have at most {MAX_MEMBERS} friends")
    secret = secrets.token_urlsafe(32)
    m = GroupMember(group_id=g.id, name=name, diet=diet, allergens=allergens, secret_hash=_hash(secret))
    db.add(m)
    db.commit()
    return m.id, secret


def member_of(db: Session, token: str, secret: str) -> tuple[GroupOrder, GroupMember]:
    g = _by_token(db, token)
    for m in g.members:
        if secrets.compare_digest(m.secret_hash, _hash(secret)):
            return g, m
    raise CommerceError("NOT_A_MEMBER", "join this group order first")


def _refusal(g: GroupOrder, m: GroupMember, dish: Dish) -> str | None:
    own = check_dish(diet=m.diet, user_allergens=m.allergens, dish_name=dish.name, veg_type=dish.veg_type,
                     jain_friendly=dish.jain_friendly, dish_allergens=dish.allergens)
    if own:
        return "; ".join(v.detail for v in own)
    if dish_violations(g.host, dish):  # don't reveal which allergy or diet the host has
        return "not available for this group order (host's food settings)"
    return None


def menu(db: Session, token: str, secret: str) -> list[GroupDish]:
    g, m = member_of(db, token, secret)
    out = []
    for d in db.scalars(select(Dish).where(Dish.restaurant_id == g.restaurant_id).order_by(Dish.id)):
        why = _refusal(g, m, d)
        out.append(GroupDish(id=d.id, name=d.name, veg_type=d.veg_type, spice_level=d.spice_level,
                             allergens=sorted(d.allergens), price=d.price, rating=d.rating,
                             allowed=why is None, reason=why))
    return sorted(out, key=lambda d: (not d.allowed, -d.rating))


def set_item(db: Session, token: str, secret: str, dish_id: str, quantity: int) -> GroupOut:
    g, m = member_of(db, token, secret)
    _lock_open(db, g.id)
    item = db.get(GroupItem, (m.id, dish_id))
    if quantity == 0:
        if item:
            db.delete(item)
    else:
        dish = db.get(Dish, dish_id)
        if dish is None or dish.restaurant_id != g.restaurant_id:
            raise CommerceError("NOT_FOUND", "that dish is not on this restaurant's menu")
        why = _refusal(g, m, dish)
        if why:
            raise CommerceError("UNSAFE_DISH", f"'{dish.name}' can't be added: {why}")
        if item:
            item.quantity = quantity
        else:
            db.add(GroupItem(member_id=m.id, dish_id=dish_id, quantity=quantity))
    db.commit()
    return public_view(db, token)
