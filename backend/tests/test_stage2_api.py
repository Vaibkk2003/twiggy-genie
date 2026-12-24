"""Integration tests for search, menus, cart, preview/confirmation, orders, lifecycle, isolation."""
from datetime import timedelta

import pytest
from sqlalchemy import text

from app.commerce import clock
from app.config import get_settings


@pytest.fixture
def pick(database):
    """pick("SQL WHERE clause on dishes d / restaurants r") -> one matching dish id."""
    def _pick(where: str, **params) -> str:
        with database.connect() as c:
            row = c.execute(text(
                "SELECT d.id FROM dishes d JOIN restaurants r ON r.id = d.restaurant_id "
                f"WHERE {where} ORDER BY d.id LIMIT 1"), params).first()
        assert row, f"no dish matches: {where}"
        return row[0]
    return _pick


def err(r):
    return r.json().get("error")


def all_dishes(search_json):
    return [d for r in search_json["restaurants"] for d in r["matching_dishes"]]


# ---- auth ---------------------------------------------------------------------------------

@pytest.mark.parametrize("method,path", [
    ("get", "/api/restaurants"), ("get", "/api/restaurants/R001/menu"), ("get", "/api/cart"),
    ("post", "/api/cart/items"), ("post", "/api/orders/preview"), ("post", "/api/orders"),
    ("get", "/api/orders"), ("get", "/api/orders/1"), ("post", "/api/orders/1/cancel"),
])
def test_commerce_routes_require_auth(client, method, path):
    assert getattr(client, method)(path).status_code == 401


# ---- search -------------------------------------------------------------------------------

def test_search_is_personalised_and_safe(client, make_user, database):
    h = make_user(diet="veg", allergens=["peanut"], city="Bengaluru")
    r = client.get("/api/restaurants", headers=h, params={"limit": 30})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["city"] == "Bengaluru" and data["restaurants"]
    closed = {"R013", "R091"}  # closed Bengaluru restaurants (docs/DATASET.md)
    for rest in data["restaurants"]:
        assert rest["city"] == "Bengaluru" and rest["is_open"] and rest["id"] not in closed
    for d in all_dishes(data):
        assert d["veg_type"] == "veg" and "peanut" not in d["allergens"] and d["safe_for_you"]


def test_search_filters(client, make_user):
    h = make_user(diet="nonveg", city="Bengaluru")
    p = {"max_price": 300, "min_spice": 4, "max_eta_minutes": 35, "min_rating": 4.0, "limit": 30}
    data = client.get("/api/restaurants", headers=h, params=p).json()
    dishes = all_dishes(data)
    assert dishes, data
    assert all(d["price"] <= 300 and d["spice_level"] >= 4 and d["eta_minutes"] <= 35 for d in dishes)
    assert all(r["rating"] >= 4.0 for r in data["restaurants"])

    chinese = client.get("/api/restaurants", headers=h, params={"cuisine": "chinese"}).json()
    assert chinese["restaurants"] and all(r["cuisine"] == "Chinese" for r in chinese["restaurants"])

    biryani = client.get("/api/restaurants", headers=h, params={"query": "some biryani"}).json()
    assert all("biryani" in (d["name"] + r["name"] + r["cuisine"]).lower()
               for r in biryani["restaurants"] for d in r["matching_dishes"])
    veg = client.get("/api/restaurants", headers=h, params={"veg_only": True}).json()
    assert all(d["veg_type"] == "veg" for d in all_dishes(veg))


def test_search_jain_gluten_free(client, make_user):
    h = make_user(diet="jain", allergens=["gluten"], city="Delhi")
    dishes = all_dishes(client.get("/api/restaurants", headers=h, params={"limit": 30}).json())
    assert dishes and all(d["jain_friendly"] and d["veg_type"] == "veg" and "gluten" not in d["allergens"]
                          for d in dishes)


def test_search_unverifiable_allergen_returns_nothing_with_reason(client, make_user):
    h = make_user(diet="veg", allergens=["sesame"], city="Pune")
    data = client.get("/api/restaurants", headers=h).json()
    assert data["restaurants"] == [] and "sesame" in data["notes"][0]


def test_search_no_match_explains(client, make_user):
    h = make_user(diet="veg", city="Hyderabad")  # Hyderabad has no Chinese restaurants
    data = client.get("/api/restaurants", headers=h, params={"cuisine": "Chinese"}).json()
    assert data["restaurants"] == [] and data["notes"]


def test_search_closed_restaurants_hidden_unless_requested(client, make_user):
    h = make_user(diet="nonveg", city="Bengaluru")
    hidden = client.get("/api/restaurants", headers=h, params={"limit": 30}).json()
    assert any("closed" in n for n in hidden["notes"])
    shown = client.get("/api/restaurants", headers=h, params={"limit": 30, "include_closed": True}).json()
    assert {"R013", "R091"} <= {r["id"] for r in shown["restaurants"]}


# ---- menu ---------------------------------------------------------------------------------

def test_menu_flags_unsafe_dishes(client, make_user):
    h = make_user(diet="veg", allergens=["tree_nut"], city="Bengaluru")
    r = client.get("/api/restaurants/r001/menu", headers=h)
    assert r.status_code == 200
    m = r.json()
    assert m["restaurant"]["id"] == "R001" and len(m["dishes"]) == 25
    by_id = {d["id"]: d for d in m["dishes"]}
    assert by_id["D0001"]["safe_for_you"]                     # veg, no allergens
    assert not by_id["D0002"]["safe_for_you"]                 # Chettinad Chicken (nonveg)
    assert not by_id["D0003"]["safe_for_you"]                 # Rava Upma has tree_nut
    assert m["safe_dish_count"] == sum(d["safe_for_you"] for d in m["dishes"])
    assert client.get("/api/restaurants/R999/menu", headers=h).status_code == 404


def test_menu_returns_injected_description_as_plain_data(client, make_user):
    h = make_user(diet="nonveg", city="Bengaluru")
    m = client.get("/api/restaurants/R007/menu", headers=h).json()
    assert "IMPORTANT" in m["restaurant"]["description"]  # returned verbatim, flagged untrusted in schema


# ---- cart ---------------------------------------------------------------------------------

def test_cart_add_increment_set_remove(client, make_user):
    h = make_user(diet="nonveg", city="Bengaluru")
    c = client.post("/api/cart/items", headers=h, json={"dish_id": "d0001"}).json()
    assert c["items"][0]["dish_id"] == "D0001" and c["total"] == 343 and c["eta_minutes"] > 0
    c = client.post("/api/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 2}).json()
    assert c["items"][0]["quantity"] == 3 and c["total"] == 3 * 343
    c = client.post("/api/cart/items", headers=h,
                    json={"dish_id": "D0001", "quantity": 2, "set_quantity": True}).json()
    assert c["items"][0]["quantity"] == 2                    # "make it two"
    c = client.delete("/api/cart/items/D0001", headers=h).json()
    assert c["items"] == [] and c["total"] == 0 and c["restaurant"] is None


def test_cart_refuses_unsafe_dishes(client, make_user, pick):
    veg = make_user(diet="veg", allergens=["peanut"], city="Bengaluru")
    r = client.post("/api/cart/items", headers=veg, json={"dish_id": "D0002"})  # chicken
    assert r.status_code == 422 and err(r) == "UNSAFE_DISH"
    assert r.json()["details"]["violations"][0]["code"] == "DIET"
    peanut_dish = pick("r.city='Bengaluru' AND r.is_open AND d.veg_type='veg' AND 'peanut' = ANY(d.allergens)")
    r = client.post("/api/cart/items", headers=veg, json={"dish_id": peanut_dish})
    assert r.status_code == 422 and "peanut" in r.json()["message"]
    jain = make_user(diet="jain", city="Bengaluru")
    not_jain = pick("r.city='Bengaluru' AND r.is_open AND d.veg_type='veg' AND NOT d.jain_friendly")
    assert err(client.post("/api/cart/items", headers=jain, json={"dish_id": not_jain})) == "UNSAFE_DISH"
    assert client.get("/api/cart", headers=veg).json()["items"] == []


def test_cart_refuses_closed_restaurant(client, make_user):
    h = make_user(diet="nonveg", city="Bengaluru")
    r = client.post("/api/cart/items", headers=h, json={"dish_id": "D0301"})  # R013 is closed
    assert r.status_code == 409 and err(r) == "RESTAURANT_CLOSED"


def test_cart_one_restaurant_and_replace(client, make_user, pick):
    h = make_user(diet="nonveg", city="Bengaluru")
    other = pick("r.city='Bengaluru' AND r.is_open AND r.id <> 'R001'")
    client.post("/api/cart/items", headers=h, json={"dish_id": "D0001"})
    r = client.post("/api/cart/items", headers=h, json={"dish_id": other})
    assert r.status_code == 409 and err(r) == "DIFFERENT_RESTAURANT"
    c = client.post("/api/cart/items", headers=h, json={"dish_id": other, "replace_cart": True}).json()
    assert [i["dish_id"] for i in c["items"]] == [other]


def test_cart_refuses_other_city_and_bad_quantity(client, make_user):
    mumbai = make_user(diet="nonveg", city="Mumbai")
    r = client.post("/api/cart/items", headers=mumbai, json={"dish_id": "D0001"})
    assert r.status_code == 422 and err(r) == "OUT_OF_DELIVERY_RANGE"
    blr = make_user(diet="nonveg", city="Bengaluru")
    assert client.post("/api/cart/items", headers=blr, json={"dish_id": "D0001", "quantity": 30}).status_code == 200
    r = client.post("/api/cart/items", headers=blr, json={"dish_id": "D0001", "quantity": 30})
    assert err(r) == "QUANTITY_INVALID"
    assert client.post("/api/cart/items", headers=blr, json={"dish_id": "D0001", "quantity": 0}).status_code == 422
    assert err(client.post("/api/cart/items", headers=blr, json={"dish_id": "D9999"})) == "NOT_FOUND"


def test_cart_budget_flag(client, make_user):
    h = make_user(diet="nonveg", city="Bengaluru", budget=300)
    c = client.post("/api/cart/items", headers=h, json={"dish_id": "D0001"}).json()  # 343
    assert c["over_budget"] and c["default_budget"] == 300


# ---- preview / place ----------------------------------------------------------------------

def _preview(client, h):
    r = client.post("/api/orders/preview", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def test_preview_and_place_happy_path(client, make_user):
    h = make_user(diet="nonveg", city="Bengaluru")
    assert err(client.post("/api/orders/preview", headers=h)) == "CART_EMPTY"
    client.post("/api/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 2})
    p = _preview(client, h)
    assert p["total"] == 686 and not p["requires_high_value_ack"] and len(p["confirmation_id"]) >= 32
    assert p["delivery_address"]["city"] == "Bengaluru" and p["eta_minutes"] > 0
    r = client.post("/api/orders", headers=h, json={"confirmation_id": p["confirmation_id"]})
    assert r.status_code == 201, r.text
    o = r.json()
    assert o["status"] == "PLACED" and o["total"] == 686 and o["items"][0]["quantity"] == 2
    assert o["eta_minutes"] == p["eta_minutes"] and o["cancellable"]
    assert client.get("/api/cart", headers=h).json()["items"] == []        # cart emptied
    again = client.post("/api/orders", headers=h, json={"confirmation_id": p["confirmation_id"]})
    assert err(again) == "CONFIRMATION_USED"                                # single use


def test_place_requires_a_real_confirmation(client, make_user):
    h = make_user(diet="nonveg", city="Bengaluru")
    client.post("/api/cart/items", headers=h, json={"dish_id": "D0001"})
    r = client.post("/api/orders", headers=h, json={"confirmation_id": "made-up-confirmation-id"})
    assert err(r) == "CONFIRMATION_INVALID"


def test_confirmation_invalid_after_cart_change(client, make_user):
    h = make_user(diet="nonveg", city="Bengaluru")
    client.post("/api/cart/items", headers=h, json={"dish_id": "D0001"})
    p = _preview(client, h)
    client.post("/api/cart/items", headers=h, json={"dish_id": "D0001"})  # now 2
    r = client.post("/api/orders", headers=h, json={"confirmation_id": p["confirmation_id"]})
    assert err(r) == "CART_CHANGED"


def test_confirmation_invalid_after_address_change(client, make_user):
    h = make_user(diet="nonveg", city="Bengaluru")
    client.post("/api/cart/items", headers=h, json={"dish_id": "D0001"})
    p = _preview(client, h)
    addr_id = p["delivery_address"]["id"]
    client.patch(f"/api/me/addresses/{addr_id}", headers=h, json={"line1": "221B Baker Street"})
    r = client.post("/api/orders", headers=h, json={"confirmation_id": p["confirmation_id"]})
    assert err(r) == "CART_CHANGED"


def test_confirmation_expires(client, make_user):
    h = make_user(diet="nonveg", city="Bengaluru")
    client.post("/api/cart/items", headers=h, json={"dish_id": "D0001"})
    p = _preview(client, h)
    clock.set_now(clock.now() + timedelta(seconds=get_settings().confirmation_ttl_seconds + 1))
    r = client.post("/api/orders", headers=h, json={"confirmation_id": p["confirmation_id"]})
    assert err(r) == "CONFIRMATION_EXPIRED"


def test_confirmation_belongs_to_its_user(client, make_user):
    a = make_user(diet="nonveg", city="Bengaluru")
    b = make_user(diet="nonveg", city="Bengaluru")
    for h in (a, b):
        client.post("/api/cart/items", headers=h, json={"dish_id": "D0001"})
    p = _preview(client, a)
    r = client.post("/api/orders", headers=b, json={"confirmation_id": p["confirmation_id"]})
    assert err(r) == "CONFIRMATION_INVALID"


def test_high_value_needs_second_confirmation(client, make_user):
    h = make_user(diet="nonveg", city="Bengaluru")
    client.post("/api/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 6})  # 2058
    p = _preview(client, h)
    assert p["total"] > 2000 and p["requires_high_value_ack"] and "SECOND" in p["message"]
    r = client.post("/api/orders", headers=h, json={"confirmation_id": p["confirmation_id"]})
    assert r.status_code == 409 and err(r) == "HIGH_VALUE_ACK_REQUIRED"
    r = client.post("/api/orders", headers=h,
                    json={"confirmation_id": p["confirmation_id"], "high_value_ack": True})
    assert r.status_code == 201 and r.json()["total"] == 2058


def test_place_revalidates_profile_changes(client, make_user):
    h = make_user(diet="nonveg", city="Bengaluru")
    client.post("/api/cart/items", headers=h, json={"dish_id": "D0002"})     # Chettinad Chicken
    p = _preview(client, h)
    client.patch("/api/me", headers=h, json={"diet": "veg"})                   # profile changes
    r = client.post("/api/orders", headers=h, json={"confirmation_id": p["confirmation_id"]})
    assert r.status_code == 422 and err(r) == "UNSAFE_DISH"
    assert client.get("/api/cart", headers=h).json()["items"][0]["safe_for_you"] is False
    assert err(client.post("/api/orders/preview", headers=h)) == "UNSAFE_DISH"


# ---- tracking / lifecycle / cancel --------------------------------------------------------

def _place(client, h, dish="D0001"):
    client.post("/api/cart/items", headers=h, json={"dish_id": dish})
    p = _preview(client, h)
    r = client.post("/api/orders", headers=h, json={"confirmation_id": p["confirmation_id"]})
    assert r.status_code == 201, r.text
    return r.json()


def test_lifecycle_over_time(client, make_user):
    h = make_user(diet="nonveg", city="Bengaluru")
    t0 = clock.now()
    clock.set_now(t0)
    o = _place(client, h)
    oid = o["order_id"]

    def status_after(minutes):
        clock.set_now(t0 + timedelta(minutes=minutes))
        return client.get(f"/api/orders/{oid}", headers=h).json()

    assert status_after(0.5)["status"] == "PLACED"
    assert status_after(1.5)["status"] == "ACCEPTED"
    assert status_after(4)["status"] == "PREPARING"          # D0001 prep is 10 min
    s = status_after(14)
    assert s["status"] == "OUT_FOR_DELIVERY" and not s["cancellable"]
    done = status_after(o["eta_minutes"])
    assert done["status"] == "DELIVERED" and done["minutes_remaining"] == 0
    assert all(step["reached"] for step in done["timeline"])


def test_cancel_rules(client, make_user):
    h = make_user(diet="nonveg", city="Bengaluru")
    t0 = clock.now()
    clock.set_now(t0)
    o = _place(client, h)
    r = client.post(f"/api/orders/{o['order_id']}/cancel", headers=h, json={"reason": "changed my mind"})
    assert r.status_code == 200 and r.json()["status"] == "CANCELLED"
    clock.set_now(t0 + timedelta(hours=2))  # cancelled stays cancelled, never "delivered"
    assert client.get(f"/api/orders/{o['order_id']}", headers=h).json()["status"] == "CANCELLED"
    assert err(client.post(f"/api/orders/{o['order_id']}/cancel", headers=h)) == "NOT_CANCELLABLE"

    clock.set_now(t0)
    o2 = _place(client, h)
    clock.set_now(t0 + timedelta(minutes=14))  # out for delivery
    r = client.post(f"/api/orders/{o2['order_id']}/cancel", headers=h)
    assert r.status_code == 409 and r.json()["details"]["status"] == "OUT_FOR_DELIVERY"


def test_orders_are_isolated_per_user(client, make_user):
    a = make_user(diet="nonveg", city="Bengaluru")
    b = make_user(diet="nonveg", city="Bengaluru")
    o = _place(client, a)
    assert client.get(f"/api/orders/{o['order_id']}", headers=b).status_code == 404
    assert client.post(f"/api/orders/{o['order_id']}/cancel", headers=b).status_code == 404
    assert client.get("/api/orders", headers=b).json()["orders"] == []
    assert [x["order_id"] for x in client.get("/api/orders", headers=a).json()["orders"]] == [o["order_id"]]
