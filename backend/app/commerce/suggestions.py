"""Dish ideas for right now, from the time of day in India and the weather in the user's city.

Rule-based, no AI call: only dishes that search_restaurants already considers safe, open and in range are
suggested, and nothing is added to the cart. Weather comes from Open-Meteo (free, no key); only the city
centre's coordinates are sent, never the user's address. If it fails, suggestions use the time alone.
"""
import logging
import threading
import time
from datetime import timedelta, timezone

import httpx
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.commerce import catalog, clock
from app.domain import CITY_CENTERS
from app.models import User

IST = timezone(timedelta(hours=5, minutes=30))
WEATHER_CACHE_SECONDS = 1800

# (first hour, slot, reason, dish names in order of preference)
SLOTS = [
    (5, "breakfast", "Good for breakfast", ["Masala Dosa", "Idli Sambar", "Medu Vada", "Rava Upma", "Aloo Paratha"]),
    (11, "lunch", "A proper lunch", ["Veg Thali", "Chicken Biryani", "Veg Dum Biryani", "Millet Khichdi", "Jeera Rice"]),
    (16, "evening snack", "Evening snack time", ["Pani Puri", "Vada Pav", "Bhel Puri", "Dabeli", "Kathi Roll", "Medu Vada"]),
    (19, "dinner", "Dinner favourite", ["Butter Chicken", "Paneer Butter Masala", "Dal Makhani", "Chicken Biryani",
                                       "Veg Dum Biryani", "Chole Bhature"]),
    (23, "late night", "Late-night craving", ["Kathi Roll", "Veg Hakka Noodles", "Schezwan Fried Rice", "Chocolate Brownie",
                                              "Veg Dum Biryani", "Masala Dosa"]),
]
WEATHER_PICKS = {
    "rainy": ("Made for rainy weather", ["Vada Pav", "Pav Bhaji", "Medu Vada", "Chole Bhature", "Masala Dosa"]),
    "hot": ("Light for a hot day", ["Fruit Custard", "Quinoa Salad", "Sprouts Chaat", "Bhel Puri", "Lemon Rice"]),
    "cold": ("Warming on a cold day", ["Dal Makhani", "Gulab Jamun", "Rogan Josh", "Chole Bhature", "Idli Sambar"]),
}


class Weather(BaseModel):
    temperature_c: float
    kind: str  # rainy | hot | cold | mild


class Suggestion(BaseModel):
    dish: str
    restaurant: str
    price: int
    eta_minutes: int | None
    reason: str
    prompt: str  # what tapping it says to Genie


class Suggestions(BaseModel):
    slot: str
    weather: Weather | None
    suggestions: list[Suggestion]


def slot_at(hour: int) -> tuple[str, str, list[str]]:
    current = SLOTS[-1]  # before 5 am is still late night
    for s in SLOTS:
        if hour >= s[0]:
            current = s
    return current[1:]


def classify(temperature_c: float, precipitation: float, code: int) -> str:
    if precipitation >= 0.1 or code >= 51:  # WMO codes 51+: drizzle, rain, snow, showers, thunderstorm
        return "rainy"
    return "hot" if temperature_c >= 32 else "cold" if temperature_c <= 18 else "mild"


_cache: dict[str, tuple[float, Weather | None]] = {}
_lock = threading.Lock()


def get_weather(city: str) -> Weather | None:
    with _lock:
        hit = _cache.get(city)
        if hit and time.monotonic() - hit[0] < WEATHER_CACHE_SECONDS:
            return hit[1]
    lat, lng = CITY_CENTERS[city]
    try:
        r = httpx.get("https://api.open-meteo.com/v1/forecast", timeout=3, params={
            "latitude": lat, "longitude": lng, "current": "temperature_2m,precipitation,weather_code"})
        r.raise_for_status()
        c = r.json()["current"]
        w = Weather(temperature_c=c["temperature_2m"],
                    kind=classify(c["temperature_2m"], c["precipitation"], c["weather_code"]))
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as e:
        logging.getLogger("suggestions").warning("weather unavailable: %s", type(e).__name__)
        w = None  # cached too, so an outage doesn't slow every request
    with _lock:
        _cache[city] = (time.monotonic(), w)
    return w


def suggest(db: Session, user: User, limit: int = 3) -> Suggestions:
    city, *_ = catalog.delivery_point(user)
    slot, slot_reason, slot_dishes = slot_at(clock.now().astimezone(IST).hour)
    weather = get_weather(city)
    found = catalog.search_restaurants(db, user, max_price=user.default_budget, limit=30, dishes_per_restaurant=25)
    available = [(d, r) for r in found.restaurants for d in r.matching_dishes]

    # Weather idea first, then time of day.
    wanted: list[tuple[str, str]] = []
    if weather and weather.kind in WEATHER_PICKS:
        reason, names = WEATHER_PICKS[weather.kind]
        first = next((n for n in names if any(n in d.name for d, _ in available)), None)
        if first:
            wanted.append((first, reason))
    wanted += [(n, slot_reason) for n in slot_dishes]

    out: list[Suggestion] = []
    used: set[str] = set()
    for name, reason in wanted:
        options = [(d, r) for d, r in available if name in d.name]
        if len(out) == limit or name in used or not options:
            continue
        used.add(name)
        d, r = max(options, key=lambda x: (x[0].rating, -x[0].price))
        out.append(Suggestion(dish=d.name, restaurant=r.name, price=d.price, eta_minutes=d.eta_minutes,
                              reason=reason, prompt=f"I'd like {d.name} from {r.name}"))
    return Suggestions(slot=slot, weather=weather, suggestions=out)
