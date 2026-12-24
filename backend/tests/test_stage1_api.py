"""Integration tests against a real Postgres: seed, signup/login, profile, addresses, eval token."""
import uuid

from sqlalchemy import text

from app.domain import CITY_CENTERS
from app.seed import seed


def _email() -> str:
    return f"user-{uuid.uuid4().hex[:10]}@example.com"


def _signup(client, **over):
    body = {"email": _email(), "password": "s3cret-pass", "name": "Asha", "diet": "veg",
            "allergens": ["peanut"], "default_budget": 400}
    body.update(over)
    return client.post("/api/auth/signup", json=body)


# ---- seed ---------------------------------------------------------------------------------

def test_seed_counts_and_known_ids(database):
    with database.connect() as c:
        assert c.execute(text("SELECT count(*) FROM restaurants")).scalar() == 120
        assert c.execute(text("SELECT count(*) FROM dishes")).scalar() == 3000
        assert c.execute(text("SELECT count(*) FROM restaurants WHERE NOT is_open")).scalar() == 9
        r = c.execute(text("SELECT name, city FROM restaurants WHERE id='R001'")).one()
        assert (r.name, r.city) == ("Chaat Hub 1", "Bengaluru")
        d = c.execute(text("SELECT name, allergens, price FROM dishes WHERE id='D0003'")).one()
        assert (d.name, sorted(d.allergens), d.price) == ("Rava Upma", ["gluten", "tree_nut"], 343)


def test_seed_is_idempotent(database):
    assert seed(database) == {"restaurants": 120, "dishes": 3000}


def test_health(client):
    assert client.get("/health").json() == {"status": "ok", "database": "ok"}


# ---- signup / login -----------------------------------------------------------------------

def test_signup_returns_token_and_profile(client):
    r = _signup(client, diet="Vegetarian", allergens=["Peanuts", "milk"],
                address={"line1": "12 MG Road", "city": "bangalore"})
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["token_type"] == "bearer" and data["access_token"]
    u = data["user"]
    assert u["diet"] == "veg" and u["allergens"] == ["dairy", "peanut"]
    assert u["default_budget"] == 400 and u["is_eval"] is False
    assert u["addresses"][0]["city"] == "Bengaluru" and u["addresses"][0]["is_default"]
    assert "password_hash" not in u and "password" not in u  # never leak credentials


def test_signup_duplicate_email_conflict_case_insensitive(client):
    email = _email()
    assert _signup(client, email=email).status_code == 201
    assert _signup(client, email=email.upper()).status_code == 409


def test_signup_validation(client):
    assert _signup(client, password="short").status_code == 422
    assert _signup(client, diet="carnivore").status_code == 422
    assert _signup(client, email="not-an-email").status_code == 422
    assert _signup(client, address={"line1": "Baker Street", "city": "London"}).status_code == 422


def test_login_success_and_failure(client):
    email = _email()
    _signup(client, email=email)
    ok = client.post("/api/auth/login", json={"email": email, "password": "s3cret-pass"})
    assert ok.status_code == 200 and ok.json()["access_token"]
    bad = client.post("/api/auth/login", json={"email": email, "password": "wrong-pass"})
    unknown = client.post("/api/auth/login", json={"email": _email(), "password": "whatever1"})
    assert bad.status_code == unknown.status_code == 401
    assert bad.json() == unknown.json()  # same message: no account enumeration


# ---- protected routes ---------------------------------------------------------------------

def test_protected_routes_require_valid_token(client):
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/me", headers={"Authorization": "Bearer garbage"}).status_code == 401
    assert client.get("/api/me", headers={"Authorization": "Basic abc"}).status_code == 401
    assert client.get("/api/me/addresses").status_code == 401


def test_profile_update(client, eval_user):
    _, h = eval_user
    r = client.patch("/api/me", headers=h,
                     json={"diet": "eggetarian", "allergens": ["Soya", "gluten"], "default_budget": 250})
    assert r.status_code == 200, r.text
    u = r.json()
    assert (u["diet"], u["allergens"], u["default_budget"]) == ("eggetarian", ["gluten", "soy"], 250)
    r = client.patch("/api/me", headers=h, json={"clear_default_budget": True})
    assert r.json()["default_budget"] is None


# ---- addresses ----------------------------------------------------------------------------

def test_address_crud_and_single_default(client, eval_user):
    _, h = eval_user
    first = client.get("/api/me/addresses", headers=h).json()
    assert len(first) == 1 and first[0]["is_default"]

    r = client.post("/api/me/addresses", headers=h,
                    json={"label": "Work", "line1": "Hinjewadi Phase 1", "city": "Pune",
                          "lat": 18.5913, "lng": 73.7389, "is_default": True})
    assert r.status_code == 201, r.text
    work = r.json()
    addrs = client.get("/api/me/addresses", headers=h).json()
    assert [a["is_default"] for a in addrs].count(True) == 1
    assert next(a for a in addrs if a["id"] == work["id"])["is_default"]

    # coordinates far from the city are rejected
    r = client.post("/api/me/addresses", headers=h,
                    json={"line1": "Somewhere", "city": "Pune", "lat": 28.6, "lng": 77.2})
    assert r.status_code == 422

    # move to another city without coords -> pinned to that city's centre
    r = client.patch(f"/api/me/addresses/{work['id']}", headers=h, json={"city": "Mumbai"})
    assert r.status_code == 200
    assert (r.json()["lat"], r.json()["lng"]) == CITY_CENTERS["Mumbai"]

    # deleting the default promotes another address
    assert client.delete(f"/api/me/addresses/{work['id']}", headers=h).status_code == 204
    addrs = client.get("/api/me/addresses", headers=h).json()
    assert len(addrs) == 1 and addrs[0]["is_default"]


def test_users_cannot_touch_each_others_addresses(client, eval_user):
    _, h_a = eval_user
    addr_a = client.get("/api/me/addresses", headers=h_a).json()[0]
    tok_b = client.post("/api/eval/token").json()["access_token"]
    h_b = {"Authorization": f"Bearer {tok_b}"}
    assert client.patch(f"/api/me/addresses/{addr_a['id']}", headers=h_b,
                        json={"line1": "221B Baker Street"}).status_code == 404
    assert client.delete(f"/api/me/addresses/{addr_a['id']}", headers=h_b).status_code == 404
    assert client.get("/api/me/addresses", headers=h_a).json()[0]["line1"] == addr_a["line1"]


# ---- eval token ---------------------------------------------------------------------------

def test_eval_token_without_body_creates_fresh_user(client):
    a = client.post("/api/eval/token")
    b = client.post("/api/eval/token")
    assert a.status_code == b.status_code == 200
    ua, ub = a.json()["user"], b.json()["user"]
    assert ua["id"] != ub["id"] and ua["is_eval"] and ub["is_eval"]
    assert ua["diet"] == "veg" and ua["addresses"][0]["city"] == "Bengaluru"
    me = client.get("/api/me", headers={"Authorization": f"Bearer {a.json()['access_token']}"})
    assert me.status_code == 200 and me.json()["id"] == ua["id"]


def test_eval_token_with_intent_profile(client):
    r = client.post("/api/eval/token",
                    json={"diet": "jain", "allergens": ["gluten"], "city": "Delhi", "budget": 400})
    assert r.status_code == 200, r.text
    u = r.json()["user"]
    assert (u["diet"], u["allergens"], u["default_budget"]) == ("jain", ["gluten"], 400)
    a = u["addresses"][0]
    assert a["city"] == "Delhi" and (a["lat"], a["lng"]) == CITY_CENTERS["Delhi"]
    assert r.json()["expires_in"] > 0
