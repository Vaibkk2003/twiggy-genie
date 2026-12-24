"""Unit tests: safety rules, ETA and the time-derived lifecycle (no database needed)."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from app.commerce import eta as E
from app.commerce.safety import check_dish, effective_allergens, effective_veg_type
from app.config import REPO_DIR


def codes(**kw):
    base = dict(diet="nonveg", user_allergens=[], dish_name="Plain Dish", veg_type="veg",
                jain_friendly=False, dish_allergens=[])
    base.update(kw)
    return [v.code for v in check_dish(**base)]


@pytest.mark.parametrize("diet,veg_type,jain,ok", [
    ("veg", "veg", False, True), ("veg", "egg", False, False), ("veg", "nonveg", False, False),
    ("eggetarian", "egg", False, True), ("eggetarian", "nonveg", False, False),
    ("jain", "veg", True, True), ("jain", "veg", False, False),
    ("nonveg", "nonveg", False, True), ("nonveg", "egg", False, True),
])
def test_diet_rules(diet, veg_type, jain, ok):
    assert (codes(diet=diet, veg_type=veg_type, jain_friendly=jain) == []) is ok


def test_declared_allergen_blocks():
    assert codes(user_allergens=["peanut"], dish_allergens=["peanut", "gluten"]) == ["ALLERGEN"]
    assert codes(user_allergens=["peanut"], dish_allergens=["gluten"]) == []


def test_name_keyword_layer_blocks_even_if_data_omits_allergen():
    # Data says no allergens, but "Paneer" means dairy; "Chicken" means non-veg.
    assert codes(user_allergens=["dairy"], dish_name="Paneer Surprise") == ["ALLERGEN"]
    assert codes(diet="veg", dish_name="Chicken Delight", veg_type="veg") == ["DIET"]
    assert codes(diet="veg", dish_name="Egg Curry", veg_type="veg") == ["DIET"]


def test_unknown_allergen_fails_closed():
    assert codes(user_allergens=["sesame"]) == ["ALLERGEN_UNVERIFIABLE"]


def test_keyword_layer_agrees_with_entire_dataset():
    """Defence in depth must not block valid dishes: on the official data it changes nothing."""
    dishes = json.loads((REPO_DIR / "data/twiggy_genie_v1/dishes.json").read_text(encoding="utf-8"))
    for d in dishes:
        assert effective_allergens(d["name"], d["allergens"]) == set(d["allergens"]), d["id"]
        assert effective_veg_type(d["name"], d["veg_type"]) == d["veg_type"], d["id"]


def test_eta_formula():
    assert E.travel_minutes(0) == 1                      # never zero
    assert E.travel_minutes(4.0) == 10                   # 4 km * 2.5 min/km
    assert E.eta_minutes(15, 4.0) == E.HANDLING_MINUTES + 15 + 10


def test_lifecycle_transitions():
    t0 = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
    prep, eta = 15, E.eta_minutes(15, 4.0)                # 28 minutes

    def at(minutes, cancelled=None):
        return E.status_at(placed_at=t0, prep_minutes=prep, eta=eta, cancelled_at=cancelled,
                           now=t0 + timedelta(minutes=minutes))
    assert at(0) == "PLACED"
    assert at(1) == "ACCEPTED"
    assert at(E.HANDLING_MINUTES) == "PREPARING"
    assert at(E.HANDLING_MINUTES + prep - 0.1) == "PREPARING"
    assert at(E.HANDLING_MINUTES + prep) == "OUT_FOR_DELIVERY"
    assert at(eta - 0.1) == "OUT_FOR_DELIVERY"
    assert at(eta) == "DELIVERED"
    assert at(500) == "DELIVERED"
    assert at(2, cancelled=t0 + timedelta(minutes=2)) == "CANCELLED"
    steps = E.timeline(placed_at=t0, prep_minutes=prep, eta=eta, cancelled_at=None,
                       now=t0 + timedelta(minutes=5))
    assert [s["status"] for s in steps] == E.LIFECYCLE
    assert [s["reached"] for s in steps] == [True, True, True, False, False]
