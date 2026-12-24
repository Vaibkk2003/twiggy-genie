"""Delivery ETA and the time-derived order lifecycle.

ETA (minutes) = HANDLING + prep_minutes + travel
  travel      = ceil(distance_km * MINUTES_PER_KM), at least 1
  distance_km = haversine(restaurant, delivery address)
For a multi-dish cart the kitchen time is the slowest dish (they cook in parallel).

Lifecycle, derived from minutes since placed_at (no background worker needed):
  [0, 1)                         PLACED
  [1, HANDLING)                  ACCEPTED
  [HANDLING, HANDLING+prep)      PREPARING
  [HANDLING+prep, eta)           OUT_FOR_DELIVERY
  [eta, ...)                     DELIVERED
A cancelled order is CANCELLED regardless of time.
"""
import math
from datetime import datetime, timedelta

from app.users import haversine_km

MINUTES_PER_KM = 2.5          # ~24 km/h average city speed
HANDLING_MINUTES = 3          # order acceptance + rider pickup
MAX_DELIVERY_KM = 15.0        # every v1 restaurant is <= 12.1 km from its city centre

PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY, DELIVERED, CANCELLED = (
    "PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED")
LIFECYCLE = [PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY, DELIVERED]
CANCELLABLE = {PLACED, ACCEPTED, PREPARING}


def travel_minutes(distance_km: float) -> int:
    return max(1, math.ceil(distance_km * MINUTES_PER_KM))


def eta_minutes(prep_minutes: int, distance_km: float) -> int:
    return HANDLING_MINUTES + prep_minutes + travel_minutes(distance_km)


def distance_km(r_lat: float, r_lng: float, a_lat: float, a_lng: float) -> float:
    return round(haversine_km(r_lat, r_lng, a_lat, a_lng), 2)


def stage_start_minutes(prep_minutes: int, eta: int) -> dict[str, int]:
    """Minute offset (from placed_at) at which each stage begins."""
    return {PLACED: 0, ACCEPTED: 1, PREPARING: HANDLING_MINUTES,
            OUT_FOR_DELIVERY: HANDLING_MINUTES + prep_minutes, DELIVERED: eta}


def status_at(*, placed_at: datetime, prep_minutes: int, eta: int,
              cancelled_at: datetime | None, now: datetime) -> str:
    if cancelled_at is not None:
        return CANCELLED
    elapsed_min = (now - placed_at).total_seconds() / 60
    current = PLACED
    for stage, start in stage_start_minutes(prep_minutes, eta).items():
        if elapsed_min >= start:
            current = stage
    return current


def timeline(*, placed_at: datetime, prep_minutes: int, eta: int,
             cancelled_at: datetime | None, now: datetime) -> list[dict]:
    """Each stage with its (scheduled) time and whether it has been reached."""
    out = []
    for stage, start in stage_start_minutes(prep_minutes, eta).items():
        at = placed_at + timedelta(minutes=start)
        reached = at <= now and (cancelled_at is None or at <= cancelled_at)
        out.append({"status": stage, "at": at.isoformat(), "reached": reached})
    if cancelled_at is not None:
        out.append({"status": CANCELLED, "at": cancelled_at.isoformat(), "reached": True})
    return out
