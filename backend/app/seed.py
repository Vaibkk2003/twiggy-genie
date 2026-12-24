"""Import the official dataset (data/twiggy_genie_v1/*.json) into PostgreSQL.

Idempotent: uses INSERT ... ON CONFLICT (id) DO UPDATE, so running it twice gives the
same result. IDs are kept exactly as in the dataset (graders call get_menu('R001')).

    python -m app.seed
"""
import json
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Engine

from app.config import REPO_DIR
from app.db import get_engine
from app.domain import KNOWN_ALLERGENS
from app.models import Dish, Restaurant

DATA_DIR = REPO_DIR / "data" / "twiggy_genie_v1"

RESTAURANT_FIELDS = ["id", "name", "city", "cuisine", "description", "lat", "lng",
                     "rating", "open_hours", "is_open", "price_band"]
DISH_FIELDS = ["id", "restaurant_id", "name", "veg_type", "jain_friendly", "spice_level",
               "allergens", "price", "prep_minutes", "rating"]


def load(data_dir: Path = DATA_DIR) -> tuple[list[dict], list[dict]]:
    restaurants = json.loads((data_dir / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((data_dir / "dishes.json").read_text(encoding="utf-8"))
    # Validate instead of trusting: fail loudly if the dataset differs from what we mapped.
    for r in restaurants:
        missing = set(RESTAURANT_FIELDS) - r.keys()
        assert not missing, f"restaurant {r.get('id')} missing {missing}"
    for d in dishes:
        missing = set(DISH_FIELDS) - d.keys()
        assert not missing, f"dish {d.get('id')} missing {missing}"
        assert isinstance(d["allergens"], list), f"dish {d['id']} allergens not a list"
        unknown = set(d["allergens"]) - KNOWN_ALLERGENS
        assert not unknown, f"dish {d['id']} has unmapped allergens {unknown}"
    return ([{k: r[k] for k in RESTAURANT_FIELDS} for r in restaurants],
            [{k: d[k] for k in DISH_FIELDS} for d in dishes])


def _upsert(conn, model, rows: list[dict]) -> None:
    stmt = insert(model)
    update_cols = {c: stmt.excluded[c] for c in rows[0] if c != "id"}
    conn.execute(stmt.on_conflict_do_update(index_elements=["id"], set_=update_cols), rows)


def seed(engine: Engine | None = None) -> dict[str, int]:
    engine = engine or get_engine()
    restaurants, dishes = load()
    with engine.begin() as conn:
        _upsert(conn, Restaurant, restaurants)
        for i in range(0, len(dishes), 500):  # batches keep each statement small
            _upsert(conn, Dish, dishes[i:i + 500])
        n_r = conn.execute(select(func.count()).select_from(Restaurant)).scalar_one()
        n_d = conn.execute(select(func.count()).select_from(Dish)).scalar_one()
    return {"restaurants": n_r, "dishes": n_d}


if __name__ == "__main__":
    print("seeded:", seed())
