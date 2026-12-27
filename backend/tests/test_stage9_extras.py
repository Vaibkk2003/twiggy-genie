"""Group orders, time/weather suggestions, and spoken Hindi confirmations."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.agent import policy
from app.commerce import clock, suggestions
from app.commerce.suggestions import Weather
from app.db import SessionLocal
from app.models import Dish, Restaurant


def dishes(city="Bengaluru"):
    """(restaurant_id, its dishes) for the first open restaurant selling veg, egg/non-veg and dairy dishes."""
    with SessionLocal() as db:
        for r in db.scalars(select(Restaurant).where(Restaurant.city == city, Restaurant.is_open).order_by(Restaurant.id)):
            ds = list(db.scalars(select(Dish).where(Dish.restaurant_id == r.id).order_by(Dish.id)))
            if (any(d.veg_type == "nonveg" for d in ds) and any(d.veg_type == "veg" and "dairy" in d.allergens for d in ds)
                    and sum(d.veg_type == "veg" and not d.allergens for d in ds) >= 2):
                return r.id, ds
    raise AssertionError("no suitable restaurant")


def pick(ds, fn, n=0):
    return [d for d in ds if fn(d)][n]


def plain(d):
    return d.veg_type == "veg" and not d.allergens


@pytest.fixture
def group(client, make_user):
    host = make_user(diet="veg", allergens=[], city="Bengaluru")
    _, ds = dishes()
    d = pick(ds, plain)
    assert client.post("/api/cart/items", json={"dish_id": d.id}, headers=host).status_code == 200
    r = client.post("/api/groups", headers=host)
    assert r.status_code == 201, r.text
    return host, r.json()["token"], ds


def join(client, token, name="Asha", diet="nonveg", allergens=()):
    r = client.post(f"/api/groups/{token}/join", json={"name": name, "diet": diet, "allergens": list(allergens)})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['member_token']}"}


def put(client, token, member, dish_id, quantity=1):
    return client.put(f"/api/groups/{token}/items", json={"dish_id": dish_id, "quantity": quantity}, headers=member)


def test_group_flow_ends_in_the_normal_confirmed_order(client, group):
    host, token, ds = group
    a, b = pick(ds, plain), pick(ds, plain, 1)
    asha, ravi = join(client, token), join(client, token, "Ravi")
    assert put(client, token, asha, a.id, 2).status_code == 200
    g = put(client, token, ravi, b.id).json()
    assert [(m["name"], m["subtotal"]) for m in g["members"]] == [("Asha", 2 * a.price), ("Ravi", b.price)]
    # friends never touch the host's cart
    assert client.get("/api/cart", headers=host).json()["item_count"] == 1

    cart = client.post("/api/groups/mine/checkout", headers=host).json()
    assert {i["dish_id"]: i["quantity"] for i in cart["items"]} == {a.id: 3, b.id: 1}  # host's 1 + friends'
    assert client.get("/api/orders", headers=host).json()["orders"] == []              # nothing placed
    p = client.post("/api/orders/preview", headers=host).json()
    r = client.post("/api/orders", headers=host, json={"confirmation_id": p["confirmation_id"], "high_value_ack": True})
    assert r.status_code == 201 and r.json()["total"] == 3 * a.price + b.price
    # who ordered what stays visible to the host
    assert client.get("/api/groups/mine", headers=host).json()["status"] == "closed"


def test_checkout_works_once_and_closes_the_link(client, group):
    host, token, ds = group
    asha = join(client, token)
    put(client, token, asha, pick(ds, plain).id)
    assert client.post("/api/groups/mine/checkout", headers=host).status_code == 200
    assert client.post("/api/groups/mine/checkout", headers=host).json()["error"] == "GROUP_CLOSED"
    assert put(client, token, asha, pick(ds, plain).id, 5).json()["error"] == "GROUP_CLOSED"
    r = client.post(f"/api/groups/{token}/join", json={"name": "Late", "diet": "veg"})
    assert r.json()["error"] == "GROUP_CLOSED"
    assert client.get("/api/cart", headers=host).json()["item_count"] == 2


def test_dish_must_be_safe_for_friend_and_host(client, group):
    host, token, ds = group  # host is vegetarian
    dairy = pick(ds, lambda d: d.veg_type == "veg" and "dairy" in d.allergens)
    meat = pick(ds, lambda d: d.veg_type == "nonveg")
    lactose = join(client, token, "Ravi", "nonveg", ["milk"])
    r = put(client, token, lactose, dairy.id)
    assert r.status_code == 422 and "contains dairy" in r.json()["message"]
    r = put(client, token, lactose, meat.id)  # fine for Ravi, not for the host's order
    assert r.status_code == 422
    if "dairy" not in meat.allergens:
        assert "vegetarian" not in r.json()["message"]  # the host's diet is not revealed
    unknown = join(client, token, "Mia", "nonveg", ["sesame"])
    assert put(client, token, unknown, pick(ds, plain).id).status_code == 422  # can't be verified: refuse
    menu = client.get(f"/api/groups/{token}/menu", headers=lactose).json()
    assert len(menu) == len(ds)
    assert not any(d["allowed"] for d in menu if "dairy" in d["allergens"] or d["veg_type"] != "veg")


def test_host_profile_change_blocks_checkout(client, group):
    host, token, ds = group
    dairy = pick(ds, lambda d: d.veg_type == "veg" and "dairy" in d.allergens)
    put(client, token, join(client, token), dairy.id)
    client.patch("/api/me", json={"allergens": ["dairy"]}, headers=host)
    assert client.post("/api/groups/mine/checkout", headers=host).json()["error"] == "UNSAFE_DISH"
    assert client.get("/api/cart", headers=host).json()["item_count"] == 1           # all or nothing
    assert client.get("/api/groups/mine", headers=host).json()["status"] == "open"


def test_friend_added_after_preview_does_not_change_the_order(client, group):
    host, token, ds = group
    p = client.post("/api/orders/preview", headers=host).json()
    put(client, token, join(client, token), pick(ds, plain, 1).id)
    assert client.post("/api/orders", headers=host, json={"confirmation_id": p["confirmation_id"]}).status_code == 201


def test_checkout_invalidates_an_earlier_preview(client, group):
    host, token, ds = group
    p = client.post("/api/orders/preview", headers=host).json()
    put(client, token, join(client, token), pick(ds, plain, 1).id)
    client.post("/api/groups/mine/checkout", headers=host)
    r = client.post("/api/orders", headers=host, json={"confirmation_id": p["confirmation_id"]})
    assert r.json()["error"] == "CART_CHANGED"


def test_members_are_isolated(client, group, make_user):
    host, token, ds = group
    d = pick(ds, plain).id
    asha, ravi = join(client, token), join(client, token, "Ravi")
    put(client, token, asha, d, 2)
    g = put(client, token, ravi, d, 0).json()  # Ravi removing "the" dish only affects Ravi
    assert g["members"][0]["items"][0]["quantity"] == 2
    assert put(client, token, {"Authorization": "Bearer nope"}, d).status_code == 403
    assert put(client, token, host, d).status_code == 403
    assert client.put(f"/api/groups/{token}/items", json={"dish_id": d, "quantity": 1}).status_code in (401, 403)
    # a member of one group can't use another, and a member token is not a user token
    other = make_user(diet="veg", allergens=[], city="Bengaluru")
    client.post("/api/cart/items", json={"dish_id": d}, headers=other)
    token2 = client.post("/api/groups", headers=other).json()["token"]
    assert put(client, token2, asha, d).status_code == 403
    assert client.get("/api/cart", headers=asha).status_code == 401
    assert client.get("/api/groups/mine", headers=make_user(city="Pune")).json() is None
    assert client.get("/api/groups/wrong-token").status_code == 404


def test_public_view_has_no_private_data(client, group):
    host, token, _ = group
    join(client, token, allergens=["peanut"])
    raw = client.get(f"/api/groups/{token}").text.lower()
    for secret in ("allergen", "peanut", "diet", "address", "email", "secret", token.lower()):
        assert secret not in raw


def test_expiry_cancel_and_limits(client, group):
    host, token, ds = group
    asha = join(client, token)
    d = pick(ds, plain).id
    assert put(client, token, asha, d, 11).status_code == 422
    assert put(client, token, asha, "D9999").status_code == 404
    clock.set_now(datetime.now(timezone.utc) + timedelta(hours=3, minutes=1))
    assert client.get(f"/api/groups/{token}").json()["status"] == "expired"
    assert put(client, token, asha, d).json()["error"] == "GROUP_CLOSED"
    assert client.post("/api/groups/mine/checkout", headers=host).json()["error"] == "GROUP_CLOSED"
    clock.set_now(None)
    assert client.delete("/api/groups/mine", headers=host).status_code == 204
    assert client.get(f"/api/groups/{token}").json()["status"] == "cancelled"


def test_new_group_replaces_the_old_link_and_needs_a_cart(client, group, make_user):
    host, token, _ = group
    assert client.post("/api/groups", headers=host).json()["token"] != token
    assert client.get(f"/api/groups/{token}").json()["status"] == "cancelled"
    assert client.post("/api/groups", headers=make_user(city="Pune")).json()["error"] == "CART_EMPTY"


def test_concurrent_adds_and_checkout_lose_nothing(client, group):
    host, token, ds = group
    d = pick(ds, plain, 1).id
    members = [join(client, token, f"F{i}") for i in range(6)]
    put(client, token, members[0], d)
    with ThreadPoolExecutor(7) as pool:
        adds = [pool.submit(put, client, token, m, d) for m in members[1:]]
        co = pool.submit(client.post, "/api/groups/mine/checkout", headers=host).result()
        accepted = 1 + sum(a.result().status_code == 200 for a in adds)
    assert co.status_code == 200
    # every add the server accepted is in the host's cart; the rest were told the group is closed
    assert next(i["quantity"] for i in co.json()["items"] if i["dish_id"] == d) == accepted


# ---- suggestions -------------------------------------------------------------------------------
def at_ist(hour):
    clock.set_now(datetime(2026, 12, 26, hour, 30, tzinfo=suggestions.IST))


def test_suggestions_follow_the_clock_and_are_safe(client, make_user, monkeypatch):
    monkeypatch.setattr(suggestions, "get_weather", lambda city: None)
    with SessionLocal() as db:
        by_name = {(d.name, r.name): (d, r) for d, r in db.execute(select(Dish, Restaurant).join(Restaurant))}
    for city in ("Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"):
        user = make_user(diet="jain", allergens=["dairy"], city=city, budget=350)
        for hour, slot in ((8, "breakfast"), (13, "lunch"), (17, "evening snack"), (20, "dinner"), (23, "late night"), (2, "late night")):
            at_ist(hour)
            s = client.get("/api/suggestions", headers=user).json()
            assert s["slot"] == slot and s["weather"] is None
            for x in s["suggestions"]:
                d, r = by_name[(x["dish"], x["restaurant"])]
                assert d.jain_friendly and "dairy" not in d.allergens and x["price"] <= 350 and r.is_open and r.city == city
        clock.set_now(None)
        assert client.get("/api/cart", headers=user).json()["items"] == []


def test_weather_changes_the_first_suggestion(client, make_user, monkeypatch):
    user = make_user(diet="nonveg", allergens=[], city="Mumbai")
    at_ist(13)
    monkeypatch.setattr(suggestions, "get_weather", lambda city: Weather(temperature_c=24, kind="rainy"))
    s = client.get("/api/suggestions", headers=user).json()
    assert s["suggestions"][0]["reason"] == "Made for rainy weather" and len(s["suggestions"]) == 3


def test_weather_failure_is_harmless(monkeypatch):
    def boom(*a, **k):
        raise suggestions.httpx.ConnectError("down")
    monkeypatch.setattr(suggestions.httpx, "get", boom)
    monkeypatch.setattr(suggestions, "_cache", {})
    assert suggestions.get_weather("Pune") is None


@pytest.mark.parametrize("args,kind", [((24, 0.5, 61), "rainy"), ((35, 0, 0), "hot"), ((12, 0, 1), "cold"), ((25, 0, 3), "mild")])
def test_weather_kinds(args, kind):
    assert suggestions.classify(*args) == kind


def test_confirmation_hint_names_the_shown_preview_only():
    state = {}
    preview = {"confirmation_id": "C1", "total": 2500, "requires_high_value_ack": True, "high_value_threshold": 2000}
    assert policy.confirmation_hint(state, policy.start_turn(state, "yes", None)) is None
    policy.after_tool(state, "preview_order", True, preview)
    assert policy.confirmation_hint(state, policy.start_turn(state, "make it two", None)) is None
    first = policy.confirmation_hint(state, policy.start_turn(state, "yes", None))
    assert "C1" not in first and "once more" in first
    second = policy.confirmation_hint(state, policy.start_turn(state, "haan", None))
    assert 'confirmation_id="C1"' in second and "high_value_ack=true" in second


def test_voice_changes_only_the_style_of_the_prompt():
    from app.agent.prompts import system_prompt
    profile = {"name": "A", "diet": "veg", "allergens": ["peanut"]}
    assert system_prompt(profile, voice=True).startswith(system_prompt(profile))  # all safety rules still there
    assert "Devanagari" in system_prompt(profile, voice=True) and "VOICE CONVERSATION" not in system_prompt(profile)


def test_limit_errors_are_readable_and_say_which_limit():
    from google.genai import errors
    from app.agent.genie import user_error
    def err(quota):
        return errors.ClientError(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "quota",
                                                  "details": [{"violations": [{"quotaId": quota}]}]}})
    assert "today" in user_error(err("GenerateRequestsPerDayPerProjectPerModel-FreeTier"))
    assert "a minute" in user_error(err("GenerateRequestsPerMinutePerProjectPerModel-FreeTier"))
    assert "secret" not in user_error(RuntimeError("secret detail"))


# ---- spoken Hindi (Devanagari) confirmations ------------------------------------------------------
@pytest.mark.parametrize("text", ["हाँ", "हां, ऑर्डर कर दो", "जी हाँ ऑर्डर कर दीजिए।", "ठीक है"])
def test_devanagari_confirmations(text):
    assert policy.is_explicit_confirmation(text)


@pytest.mark.parametrize("text", ["हाँ दो कर दो", "नहीं", "हाँ लेकिन दो कर दो", "हाँ एक और", "मत करो", "रुको"])
def test_devanagari_non_confirmations(text):
    assert not policy.is_explicit_confirmation(text)
