"""End-to-end smoke test of a running Twiggy Genie API (local or deployed).

    python scripts/smoke_api.py http://localhost:8000
    python scripts/smoke_api.py https://<your-backend>.onrender.com

Creates a fresh eval user, searches, adds to cart, checks a guardrail, previews, places,
re-uses the confirmation (must fail), tracks, and cancels. Exits non-zero on any failure.
"""
import sys

import httpx


def main(base: str) -> int:
    c = httpx.Client(base_url=base.rstrip("/"), timeout=60)
    failures = 0

    def check(label: str, ok: bool, info: object = "") -> None:
        nonlocal failures
        failures += not ok
        print(f"[{'PASS' if ok else 'FAIL'}] {label} {info}")

    r = c.get("/health")
    check("health", r.status_code == 200 and r.json().get("database") == "ok", r.text[:100])

    r = c.post("/api/eval/token", json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"})
    check("eval token", r.status_code == 200, r.status_code)
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}

    r = c.get("/api/restaurants", headers=h,
              params={"min_spice": 3, "max_price": 300, "max_eta_minutes": 30, "limit": 3})
    data = r.json()
    dishes = [d for rest in data["restaurants"] for d in rest["matching_dishes"]]
    check("search spicy veg <=300 <=30min", r.status_code == 200 and bool(dishes)
          and all(d["veg_type"] == "veg" and "peanut" not in d["allergens"] and d["price"] <= 300
                  and d["eta_minutes"] <= 30 for d in dishes),
          f"{data['total_restaurants']} restaurants")
    dish = dishes[0]

    r = c.get("/api/restaurants/R001/menu", headers=h)
    check("menu R001", r.status_code == 200 and len(r.json()["dishes"]) == 25)

    r = c.post("/api/cart/items", headers=h, json={"dish_id": "D0002"})
    check("guardrail: veg user cannot add chicken", r.status_code == 422 and r.json()["error"] == "UNSAFE_DISH")

    r = c.post("/api/cart/items", headers=h, json={"dish_id": dish["id"]})
    check(f"add {dish['id']} ({dish['name']})", r.status_code == 200 and r.json()["total"] == dish["price"])

    r = c.post("/api/orders/preview", headers=h)
    p = r.json()
    check("preview", r.status_code == 200 and p["total"] == dish["price"], f"eta {p.get('eta_minutes')} min")

    r = c.post("/api/orders", headers=h, json={"confirmation_id": p["confirmation_id"]})
    o = r.json()
    check("place with confirmation", r.status_code == 201 and o["status"] == "PLACED", f"order {o.get('order_id')}")

    r = c.post("/api/orders", headers=h, json={"confirmation_id": p["confirmation_id"]})
    check("confirmation is single-use", r.status_code == 409 and r.json()["error"] == "CONFIRMATION_USED")

    r = c.get(f"/api/orders/{o['order_id']}", headers=h)
    check("track", r.status_code == 200, f"{r.json()['status']}, {r.json()['minutes_remaining']} min left")

    r = c.post(f"/api/orders/{o['order_id']}/cancel", headers=h, json={"reason": "smoke test"})
    check("cancel", r.status_code == 200 and r.json()["status"] == "CANCELLED")

    print(f"\n{'ALL PASSED' if not failures else f'{failures} FAILED'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"))
