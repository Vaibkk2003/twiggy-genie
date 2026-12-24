"""Preview -> confirmation -> order, plus tracking and cancellation.

preview_order re-validates the whole cart and issues a server-side confirmation. place_order
accepts a confirmation only if it belongs to the caller, is unused and unexpired, and the cart and
address are byte-for-byte what was previewed. High-value orders also need a second explicit ack.
Every check is repeated at placement, because the cart, profile or restaurant may have changed since.
"""
import math
import secrets
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.commerce import clock
from app.commerce import eta as eta_mod
from app.commerce.cart import (address_snapshot, cart_items, cart_line, check_delivery_range,
                               dish_violations, fingerprint, resolve_address)
from app.commerce.errors import CommerceError
from app.commerce.schemas import (AddressSnapshot, CartRestaurant, OrderList, OrderOut, PreviewOut,
                                  TimelineStep)
from app.config import get_settings
from app.models import Address, CartItem, Confirmation, Order, User


def _validate_cart(user: User, items: list[CartItem], addr: Address) -> tuple[int, int, int]:
    """All order-time checks. Returns (total, prep_minutes, travel_minutes)."""
    if not items:
        raise CommerceError("CART_EMPTY", "your cart is empty")
    rest = items[0].dish.restaurant
    if not rest.is_open:
        raise CommerceError("RESTAURANT_CLOSED", f"{rest.name} is closed and cannot take orders",
                            restaurant_id=rest.id)
    problems = []
    for i in items:
        for v in dish_violations(user, i.dish):
            problems.append({"dish_id": i.dish_id, **v.to_dict()})
    if problems:
        raise CommerceError("UNSAFE_DISH",
                            "your cart has items that conflict with your diet/allergens: " +
                            "; ".join(p["detail"] for p in problems), violations=problems)
    km = check_delivery_range(items[0].dish, addr)
    total = sum(i.dish.price * i.quantity for i in items)
    prep = max(i.dish.prep_minutes for i in items)
    return total, prep, eta_mod.travel_minutes(km)


def preview_order(db: Session, user: User, address_id: int | None = None) -> PreviewOut:
    s = get_settings()
    addr = resolve_address(user, address_id)
    items = cart_items(db, user)
    total, prep, travel = _validate_cart(user, items, addr)
    eta = eta_mod.HANDLING_MINUTES + prep + travel
    now = clock.now()
    high_value = total > s.high_value_threshold
    conf = Confirmation(
        id=secrets.token_urlsafe(32), user_id=user.id, cart_fingerprint=fingerprint(items, addr),
        address_id=addr.id, total=total, requires_high_value_ack=high_value,
        created_at=now, expires_at=now + timedelta(seconds=s.confirmation_ttl_seconds),
    )
    db.add(conf)
    db.commit()
    rest = items[0].dish.restaurant
    over = user.default_budget is not None and total > user.default_budget
    msg = (f"Order from {rest.name}: ₹{total}, arriving in about {eta} min at {addr.label} ({addr.line1}). "
           "Ask the user to confirm explicitly before placing it.")
    if high_value:
        msg += (f" This order is above ₹{s.high_value_threshold}: get a SECOND explicit confirmation "
                "and call place_order with high_value_ack=true.")
    if over:
        msg += f" Note: it exceeds the user's default budget of ₹{user.default_budget}."
    return PreviewOut(
        confirmation_id=conf.id, expires_at=conf.expires_at.isoformat(),
        restaurant=CartRestaurant(id=rest.id, name=rest.name, is_open=rest.is_open),
        items=[cart_line(user, i) for i in items], total=total, eta_minutes=eta,
        delivery_address=address_snapshot(addr), default_budget=user.default_budget,
        over_budget=over, requires_high_value_ack=high_value,
        high_value_threshold=s.high_value_threshold, message=msg,
    )


def place_order(db: Session, user: User, confirmation_id: str, high_value_ack: bool = False) -> OrderOut:
    # Lock the confirmation row: two concurrent place_order calls cannot both use it.
    conf = db.scalar(select(Confirmation)
                     .where(Confirmation.id == confirmation_id, Confirmation.user_id == user.id)
                     .with_for_update())
    if conf is None:
        raise CommerceError("CONFIRMATION_INVALID", "unknown confirmation id; call preview_order first")
    now = clock.now()
    if conf.used_at is not None:
        raise CommerceError("CONFIRMATION_USED", "this confirmation was already used; preview again")
    if now >= conf.expires_at:
        raise CommerceError("CONFIRMATION_EXPIRED", "this confirmation expired; preview the order again")

    if conf.address_id is None:
        raise CommerceError("CART_CHANGED", "the delivery address was removed; preview the order again")
    addr = resolve_address(user, conf.address_id)
    items = cart_items(db, user, lock=True)
    if not items or fingerprint(items, addr) != conf.cart_fingerprint:
        raise CommerceError("CART_CHANGED",
                            "the cart or address changed after the preview; preview the order again")
    if conf.requires_high_value_ack and not high_value_ack:
        # Not consumed: the same confirmation works once the user confirms a second time.
        raise CommerceError("HIGH_VALUE_ACK_REQUIRED",
                            f"order total ₹{conf.total} is above ₹{get_settings().high_value_threshold}; "
                            "the user must confirm again, then call place_order with high_value_ack=true",
                            total=conf.total)
    total, prep, travel = _validate_cart(user, items, addr)  # re-validate at placement time

    rest = items[0].dish.restaurant
    order = Order(
        user_id=user.id, restaurant_id=rest.id, confirmation_id=conf.id,
        items=[cart_line(user, i).model_dump(include={"dish_id", "name", "price", "quantity", "line_total"})
               for i in items],
        delivery_address=address_snapshot(addr).model_dump(exclude={"id"}),
        total=total, prep_minutes=prep, travel_minutes=travel,
        eta_minutes=eta_mod.HANDLING_MINUTES + prep + travel, placed_at=now,
    )
    db.add(order)
    conf.used_at = now
    db.execute(delete(CartItem).where(CartItem.user_id == user.id))
    try:
        db.commit()
    except IntegrityError as e:  # UNIQUE(orders.confirmation_id) backstop
        db.rollback()
        raise CommerceError("CONFIRMATION_USED", "this confirmation was already used") from e
    db.refresh(order)
    return order_out(order)


def order_out(o: Order) -> OrderOut:
    now = clock.now()
    status = eta_mod.status_at(placed_at=o.placed_at, prep_minutes=o.prep_minutes, eta=o.eta_minutes,
                               cancelled_at=o.cancelled_at, now=now)
    delivery_at = o.placed_at + timedelta(minutes=o.eta_minutes)
    remaining = 0 if status in (eta_mod.DELIVERED, eta_mod.CANCELLED) else \
        max(0, math.ceil((delivery_at - now).total_seconds() / 60))
    r = o.restaurant
    return OrderOut(
        order_id=o.id, status=status,
        restaurant=CartRestaurant(id=r.id, name=r.name, is_open=r.is_open),
        items=o.items, total=o.total, delivery_address=AddressSnapshot(**o.delivery_address),
        placed_at=o.placed_at.isoformat(), eta_minutes=o.eta_minutes,
        estimated_delivery_at=delivery_at.isoformat(), minutes_remaining=remaining,
        cancellable=status in eta_mod.CANCELLABLE,
        cancelled_at=o.cancelled_at.isoformat() if o.cancelled_at else None,
        cancel_reason=o.cancel_reason,
        timeline=[TimelineStep(**t) for t in eta_mod.timeline(
            placed_at=o.placed_at, prep_minutes=o.prep_minutes, eta=o.eta_minutes,
            cancelled_at=o.cancelled_at, now=now)],
    )


def _own_order(db: Session, user: User, order_id: int, lock: bool = False) -> Order:
    stmt = (select(Order).where(Order.id == order_id, Order.user_id == user.id)
            .options(joinedload(Order.restaurant)))
    if lock:
        stmt = stmt.with_for_update(of=Order)
    order = db.scalar(stmt)
    if order is None:  # same answer for "doesn't exist" and "someone else's"
        raise CommerceError("NOT_FOUND", f"order {order_id} not found")
    return order


def track_order(db: Session, user: User, order_id: int) -> OrderOut:
    return order_out(_own_order(db, user, order_id))


def list_orders(db: Session, user: User, limit: int = 20) -> OrderList:
    rows = db.scalars(select(Order).where(Order.user_id == user.id)
                      .options(joinedload(Order.restaurant))
                      .order_by(Order.placed_at.desc()).limit(limit))
    return OrderList(orders=[order_out(o) for o in rows])


def cancel_order(db: Session, user: User, order_id: int, reason: str | None = None) -> OrderOut:
    order = _own_order(db, user, order_id, lock=True)
    current = order_out(order).status
    if current not in eta_mod.CANCELLABLE:
        raise CommerceError("NOT_CANCELLABLE", f"order {order_id} is {current} and can no longer be cancelled",
                            status=current)
    order.cancelled_at = clock.now()
    order.cancel_reason = (reason or "cancelled by user")[:300]
    db.commit()
    return order_out(order)
