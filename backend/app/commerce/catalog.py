"""Restaurant search and menus, personalised by the user's diet, allergens and address."""
import re

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.commerce import eta as eta_mod
from app.commerce.errors import CommerceError
from app.commerce.safety import (allowed_veg_types, check_dish, looks_like_prompt_injection,
                                 unverifiable_allergens)
from app.commerce.schemas import DishOut, MenuOut, RestaurantMatch, RestaurantOut, SearchResult
from app.domain import CITY_CENTERS, KNOWN_ALLERGENS, Diet, normalize_city
from app.models import Address, Dish, Restaurant, User

# Words that describe the request rather than a dish; matching on them would hide results.
_STOPWORDS = {"a", "an", "the", "some", "something", "food", "dish", "dishes", "meal", "order",
              "me", "i", "want", "get", "please", "for", "and", "or", "with", "of", "to", "in",
              "under", "below", "good", "nice", "tasty", "best", "restaurant", "restaurants",
              # descriptors handled by filters or the user's profile, never part of dish names:
              "vegetarian", "veggie", "nonveg", "non", "jain", "eggetarian", "spicy", "hot", "mild",
              "cheap", "affordable", "quick", "fast", "light", "lunch", "dinner", "breakfast", "snack",
              "free", "without", "no", "allergic", "allergy", "gluten", "dairy", "peanut", "peanuts",
              "nuts", "nut", "soy", "shellfish", "lactose", "rupees", "rs", "minutes", "mins", "within"}


def _tokens(query: str | None) -> list[str]:
    if not query:
        return []
    words = re.findall(r"[a-z0-9]+", query.lower())
    return [w for w in words if w not in _STOPWORDS and len(w) > 1][:6]


def delivery_point(user: User, city: str | None = None) -> tuple[str, float, float, Address | None]:
    """(city, lat, lng, address) used for search/ETA: the default address, else the city centre."""
    addr = user.default_address
    if city:
        city = normalize_city(city)
        if addr and addr.city == city:
            return city, addr.lat, addr.lng, addr
        return city, *CITY_CENTERS[city], None
    if addr:
        return addr.city, addr.lat, addr.lng, addr
    raise CommerceError("NO_ADDRESS", "add a delivery address (or pass a city) first")


def dish_out(user: User, dish: Dish, restaurant: Restaurant, lat: float, lng: float) -> DishOut:
    violations = check_dish(diet=user.diet, user_allergens=user.allergens, dish_name=dish.name,
                            veg_type=dish.veg_type, jain_friendly=dish.jain_friendly,
                            dish_allergens=dish.allergens)
    km = eta_mod.distance_km(restaurant.lat, restaurant.lng, lat, lng)
    return DishOut(
        id=dish.id, restaurant_id=dish.restaurant_id, name=dish.name, veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly, spice_level=dish.spice_level,
        allergens=sorted(dish.allergens), price=dish.price, prep_minutes=dish.prep_minutes,
        rating=dish.rating, eta_minutes=eta_mod.eta_minutes(dish.prep_minutes, km),
        safe_for_you=not violations, blocked_reasons=[v.detail for v in violations],
    )


def restaurant_out(r: Restaurant, lat: float | None = None, lng: float | None = None) -> RestaurantOut:
    return RestaurantOut(
        id=r.id, name=r.name, city=r.city, cuisine=r.cuisine, rating=r.rating,
        price_band=r.price_band, is_open=r.is_open, open_hours=r.open_hours,
        distance_km=None if lat is None else eta_mod.distance_km(r.lat, r.lng, lat, lng),
        description=r.description,
        description_flagged=looks_like_prompt_injection(r.description),
    )


def search_restaurants(
    db: Session, user: User, *, query: str | None = None, cuisine: str | None = None,
    city: str | None = None, veg_only: bool = False, max_price: int | None = None,
    min_rating: float | None = None, min_spice: int | None = None, max_spice: int | None = None,
    max_eta_minutes: int | None = None, include_closed: bool = False,
    limit: int = 8, dishes_per_restaurant: int = 5,
) -> SearchResult:
    city, lat, lng, _ = delivery_point(user, city)
    notes: list[str] = []
    filters = {k: v for k, v in dict(query=query, cuisine=cuisine, veg_only=veg_only or None,
               max_price=max_price, min_rating=min_rating, min_spice=min_spice,
               max_spice=max_spice, max_eta_minutes=max_eta_minutes).items() if v is not None}

    unknown = unverifiable_allergens(user.allergens)
    if unknown:
        notes.append(f"Your allergen list includes {', '.join(unknown)}, which our ingredient data does not "
                     "track, so no dish can be confirmed safe. Update your profile if this is a mistake.")
        return SearchResult(restaurants=[], total_restaurants=0, city=city, filters=filters, notes=notes)

    stmt = select(Dish, Restaurant).join(Restaurant, Dish.restaurant_id == Restaurant.id).where(
        Restaurant.city == city)
    # --- safety pre-filter in SQL (check_dish re-checks every row in Python below) ---
    stmt = stmt.where(Dish.veg_type.in_(allowed_veg_types(user.diet)))
    if user.diet == Diet.JAIN.value:
        stmt = stmt.where(Dish.jain_friendly.is_(True))
    known = [a for a in user.allergens if a in KNOWN_ALLERGENS]
    if known:
        stmt = stmt.where(~Dish.allergens.overlap(known))
    # --- user filters ---
    if veg_only:
        stmt = stmt.where(Dish.veg_type == "veg")
    if cuisine:
        stmt = stmt.where(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    if max_price is not None:
        stmt = stmt.where(Dish.price <= max_price)
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if min_spice is not None:
        stmt = stmt.where(Dish.spice_level >= min_spice)
    if max_spice is not None:
        stmt = stmt.where(Dish.spice_level <= max_spice)
    for tok in _tokens(query):
        like = f"%{tok}%"
        stmt = stmt.where(or_(Dish.name.ilike(like), Restaurant.name.ilike(like),
                              Restaurant.cuisine.ilike(like)))

    grouped: dict[str, tuple[Restaurant, list[DishOut]]] = {}
    for dish, rest in db.execute(stmt):
        d = dish_out(user, dish, rest, lat, lng)
        if not d.safe_for_you:          # defence in depth: name-keyword layer
            continue
        if max_eta_minutes is not None and d.eta_minutes > max_eta_minutes:
            continue
        grouped.setdefault(rest.id, (rest, []))[1].append(d)

    closed = [r for r, _ in grouped.values() if not r.is_open]
    if closed and not include_closed:
        notes.append(f"{len(closed)} matching restaurant(s) are closed and cannot take orders; not shown.")

    matches: list[RestaurantMatch] = []
    for rest, dishes in grouped.values():
        if not rest.is_open and not include_closed:
            continue
        dishes.sort(key=lambda d: (-d.rating, d.price))
        base = restaurant_out(rest, lat, lng)
        matches.append(RestaurantMatch(**base.model_dump(),
                                       fastest_eta_minutes=min(d.eta_minutes for d in dishes),
                                       matching_dishes=dishes[:dishes_per_restaurant]))
    matches.sort(key=lambda m: (not m.is_open, -m.matching_dishes[0].rating, -m.rating))
    if not matches:
        notes.append("No safe, open matches. Try relaxing a filter (price, spice, time, cuisine or query).")
    return SearchResult(restaurants=matches[:limit], total_restaurants=len(matches), city=city,
                        filters=filters, notes=notes)


def get_menu(db: Session, user: User, restaurant_id: str) -> MenuOut:
    rest = db.get(Restaurant, restaurant_id.strip().upper())
    if rest is None:
        raise CommerceError("NOT_FOUND", f"restaurant '{restaurant_id}' not found")
    try:
        _, lat, lng, _ = delivery_point(user, rest.city)
    except CommerceError:
        lat, lng = CITY_CENTERS[rest.city]
    dishes = [dish_out(user, d, rest, lat, lng)
              for d in db.scalars(select(Dish).where(Dish.restaurant_id == rest.id).order_by(Dish.id))]
    notes = []
    if not rest.is_open:
        notes.append("This restaurant is closed and cannot take orders right now.")
    addr = user.default_address
    if addr and addr.city != rest.city:
        notes.append(f"This restaurant is in {rest.city}; your default address is in {addr.city}, "
                     "so it cannot deliver to you.")
    safe = sum(d.safe_for_you for d in dishes)
    if safe < len(dishes):
        notes.append(f"{len(dishes) - safe} dish(es) conflict with your diet or allergens "
                     "(safe_for_you=false) and cannot be added to your cart.")
    return MenuOut(restaurant=restaurant_out(rest, lat, lng), dishes=dishes,
                   safe_dish_count=safe, notes=notes)
