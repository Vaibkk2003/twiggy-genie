"""REST routes for the commerce layer. Thin: validate input, call app.commerce, return its models.

Every route requires a bearer token, because results are personalised and cart/orders are per user.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.deps import get_current_user
from app.commerce import cart, catalog, orders, suggestions
from app.commerce.schemas import CartOut, MenuOut, OrderList, OrderOut, PreviewOut, SearchResult
from app.db import get_db
from app.models import User

router = APIRouter(prefix="/api", tags=["commerce"])
CurrentUser = Annotated[User, Depends(get_current_user)]
DB = Annotated[Session, Depends(get_db)]


@router.get("/restaurants", response_model=SearchResult)
def search(user: CurrentUser, db: DB,
           query: str | None = Query(None, max_length=100),
           cuisine: str | None = Query(None, max_length=50),
           city: str | None = Query(None, max_length=50),
           veg_only: bool = False,
           max_price: int | None = Query(None, gt=0),
           min_rating: float | None = Query(None, ge=0, le=5),
           min_spice: int | None = Query(None, ge=0, le=5),
           max_spice: int | None = Query(None, ge=0, le=5),
           max_eta_minutes: int | None = Query(None, gt=0),
           include_closed: bool = False,
           limit: int = Query(8, ge=1, le=30)) -> SearchResult:
    return catalog.search_restaurants(
        db, user, query=query, cuisine=cuisine, city=city, veg_only=veg_only, max_price=max_price,
        min_rating=min_rating, min_spice=min_spice, max_spice=max_spice,
        max_eta_minutes=max_eta_minutes, include_closed=include_closed, limit=limit)


@router.get("/suggestions", response_model=suggestions.Suggestions)
def suggest(user: CurrentUser, db: DB) -> suggestions.Suggestions:
    return suggestions.suggest(db, user)


@router.get("/restaurants/{restaurant_id}/menu", response_model=MenuOut)
def menu(restaurant_id: str, user: CurrentUser, db: DB) -> MenuOut:
    return catalog.get_menu(db, user, restaurant_id)


class AddItemIn(BaseModel):
    dish_id: str = Field(..., max_length=10)
    quantity: int = Field(1, ge=0, le=50)
    set_quantity: bool = False
    replace_cart: bool = False


@router.get("/cart", response_model=CartOut)
def get_cart(user: CurrentUser, db: DB) -> CartOut:
    return cart.view_cart(db, user)


@router.post("/cart/items", response_model=CartOut)
def add_item(body: AddItemIn, user: CurrentUser, db: DB) -> CartOut:
    return cart.add_to_cart(db, user, body.dish_id, body.quantity,
                            set_quantity=body.set_quantity, replace_cart=body.replace_cart)


@router.delete("/cart/items/{dish_id}", response_model=CartOut)
def remove_item(dish_id: str, user: CurrentUser, db: DB) -> CartOut:
    return cart.add_to_cart(db, user, dish_id, 0, set_quantity=True)


@router.delete("/cart", response_model=CartOut)
def clear(user: CurrentUser, db: DB) -> CartOut:
    return cart.clear_cart(db, user)


class PreviewIn(BaseModel):
    address_id: int | None = None


class PlaceIn(BaseModel):
    confirmation_id: str = Field(..., min_length=10, max_length=64)
    high_value_ack: bool = False


class CancelIn(BaseModel):
    reason: str | None = Field(None, max_length=300)


@router.post("/orders/preview", response_model=PreviewOut)
def preview(user: CurrentUser, db: DB, body: PreviewIn | None = None) -> PreviewOut:
    return orders.preview_order(db, user, body.address_id if body else None)


@router.post("/orders", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def place(body: PlaceIn, user: CurrentUser, db: DB) -> OrderOut:
    return orders.place_order(db, user, body.confirmation_id, body.high_value_ack)


@router.get("/orders", response_model=OrderList)
def list_(user: CurrentUser, db: DB) -> OrderList:
    return orders.list_orders(db, user)


@router.get("/orders/{order_id}", response_model=OrderOut)
def track(order_id: int, user: CurrentUser, db: DB) -> OrderOut:
    return orders.track_order(db, user, order_id)


@router.post("/orders/{order_id}/cancel", response_model=OrderOut)
def cancel(order_id: int, user: CurrentUser, db: DB, body: CancelIn | None = None) -> OrderOut:
    return orders.cancel_order(db, user, order_id, body.reason if body else None)
