"""Per-user cart. Every add is checked against the user's diet/allergens and the restaurant's state."""
import hashlib
import json

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, joinedload

from app.commerce import eta as eta_mod
from app.commerce.errors import CommerceError
from app.commerce.safety import Violation, check_dish
from app.commerce.schemas import AddressSnapshot, CartLine, CartOut, CartRestaurant
from app.models import Address, CartItem, Dish, User

MAX_QTY = 50


def dish_violations(user: User, dish: Dish) -> list[Violation]:
    return check_dish(diet=user.diet, user_allergens=user.allergens, dish_name=dish.name,
                      veg_type=dish.veg_type, jain_friendly=dish.jain_friendly,
                      dish_allergens=dish.allergens)


def cart_items(db: Session, user: User, *, lock: bool = False) -> list[CartItem]:
    stmt = (select(CartItem).where(CartItem.user_id == user.id)
            .options(joinedload(CartItem.dish).joinedload(Dish.restaurant))
            .order_by(CartItem.added_at, CartItem.dish_id))
    if lock:  # used by place_order so the cart cannot change mid-transaction
        stmt = stmt.with_for_update(of=CartItem)
    return list(db.scalars(stmt).unique())


def resolve_address(user: User, address_id: int | None = None) -> Address:
    if address_id is not None:
        for a in user.addresses:            # only this user's addresses: isolation
            if a.id == address_id:
                return a
        raise CommerceError("NOT_FOUND", f"address {address_id} not found")
    addr = user.default_address
    if addr is None:
        raise CommerceError("NO_ADDRESS", "add a delivery address to your profile first")
    return addr


def address_snapshot(a: Address) -> AddressSnapshot:
    return AddressSnapshot(id=a.id, label=a.label, line1=a.line1, city=a.city, lat=a.lat, lng=a.lng)


def check_delivery_range(dish: Dish, addr: Address) -> float:
    r = dish.restaurant
    km = eta_mod.distance_km(r.lat, r.lng, addr.lat, addr.lng)
    if r.city != addr.city or km > eta_mod.MAX_DELIVERY_KM:
        raise CommerceError("OUT_OF_DELIVERY_RANGE",
                            f"{r.name} ({r.city}) does not deliver to your address in {addr.city} ({km} km away)",
                            restaurant_id=r.id, distance_km=km)
    return km


def fingerprint(items: list[CartItem], addr: Address) -> str:
    """SHA-256 over everything a confirmation promises: dishes, quantities, prices, address."""
    payload = {
        "items": sorted([i.dish_id, i.quantity, i.dish.price] for i in items),
        "address": [addr.id, addr.line1, addr.city, round(addr.lat, 6), round(addr.lng, 6)],
    }
    return hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()


def cart_line(user: User, item: CartItem) -> CartLine:
    d = item.dish
    v = dish_violations(user, d)
    return CartLine(dish_id=d.id, name=d.name, price=d.price, quantity=item.quantity,
                    line_total=d.price * item.quantity, veg_type=d.veg_type,
                    spice_level=d.spice_level, allergens=sorted(d.allergens),
                    safe_for_you=not v, blocked_reasons=[x.detail for x in v])


def view_cart(db: Session, user: User) -> CartOut:
    items = cart_items(db, user)
    lines = [cart_line(user, i) for i in items]
    total = sum(line.line_total for line in lines)
    addr = user.default_address
    notes: list[str] = []
    rest = items[0].dish.restaurant if items else None
    eta = None
    if rest and addr:
        km = eta_mod.distance_km(rest.lat, rest.lng, addr.lat, addr.lng)
        eta = eta_mod.eta_minutes(max(i.dish.prep_minutes for i in items), km)
    if rest and not rest.is_open:
        notes.append(f"{rest.name} is closed; this cart cannot be ordered.")
    if any(not line.safe_for_you for line in lines):
        notes.append("Some items no longer match your diet/allergen profile and must be removed before ordering.")
    over = user.default_budget is not None and total > user.default_budget
    if over:
        notes.append(f"Cart total ₹{total} is above your default budget of ₹{user.default_budget}.")
    return CartOut(
        restaurant=CartRestaurant(id=rest.id, name=rest.name, is_open=rest.is_open) if rest else None,
        items=lines, item_count=sum(i.quantity for i in items), total=total, eta_minutes=eta,
        delivery_address=address_snapshot(addr) if addr else None,
        default_budget=user.default_budget, over_budget=over, notes=notes,
    )


def add_to_cart(db: Session, user: User, dish_id: str, quantity: int = 1, *,
                set_quantity: bool = False, replace_cart: bool = False) -> CartOut:
    """Add `quantity` of a dish (or, with set_quantity, set it exactly; 0 removes the line)."""
    lo = 0 if set_quantity else 1
    if not isinstance(quantity, int) or not lo <= quantity <= MAX_QTY:
        raise CommerceError("QUANTITY_INVALID", f"quantity must be between {lo} and {MAX_QTY}")
    dish_id = dish_id.strip().upper()
    dish = db.scalar(select(Dish).where(Dish.id == dish_id).options(joinedload(Dish.restaurant)))
    if dish is None:
        raise CommerceError("NOT_FOUND", f"dish '{dish_id}' not found")

    existing = db.get(CartItem, (user.id, dish_id), with_for_update=True)
    if set_quantity and quantity == 0:      # removal needs no safety checks
        if existing:
            db.delete(existing)
            db.commit()
        return view_cart(db, user)

    rest = dish.restaurant
    if not rest.is_open:
        raise CommerceError("RESTAURANT_CLOSED", f"{rest.name} is closed and cannot take orders",
                            restaurant_id=rest.id)
    violations = dish_violations(user, dish)
    if violations:
        raise CommerceError("UNSAFE_DISH", f"'{dish.name}' cannot be added: " +
                            "; ".join(v.detail for v in violations),
                            dish_id=dish.id, violations=[v.to_dict() for v in violations])
    check_delivery_range(dish, resolve_address(user))

    others = [i for i in cart_items(db, user) if i.dish.restaurant_id != rest.id]
    if others:
        if not replace_cart:
            raise CommerceError(
                "DIFFERENT_RESTAURANT",
                f"your cart has items from {others[0].dish.restaurant.name}; a cart can hold one restaurant. "
                "Pass replace_cart=true to empty it and start a new cart.",
                current_restaurant_id=others[0].dish.restaurant_id)
        db.execute(delete(CartItem).where(CartItem.user_id == user.id))
        existing = None

    new_qty = quantity if (set_quantity or existing is None) else existing.quantity + quantity
    if new_qty > MAX_QTY:
        raise CommerceError("QUANTITY_INVALID", f"at most {MAX_QTY} of one dish per order")
    if existing:
        existing.quantity = new_qty
    else:
        db.add(CartItem(user_id=user.id, dish_id=dish_id, quantity=new_qty))
    db.commit()
    return view_cart(db, user)


def clear_cart(db: Session, user: User) -> CartOut:
    db.execute(delete(CartItem).where(CartItem.user_id == user.id))
    db.commit()
    return view_cart(db, user)
