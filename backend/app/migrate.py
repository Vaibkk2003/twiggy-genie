"""Tiny migration runner: applies backend/migrations/NNN_*.sql in order, once each.

Applied file names are recorded in the schema_migrations table. Each file runs in its
own transaction, so a failing migration leaves the database unchanged.

    python -m app.migrate
"""
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.config import BACKEND_DIR
from app.db import get_engine

MIGRATIONS_DIR = BACKEND_DIR / "migrations"


def migration_files() -> list[Path]:
    return sorted(MIGRATIONS_DIR.glob("[0-9][0-9][0-9]_*.sql"))


def run_migrations(engine: Engine | None = None) -> list[str]:
    engine = engine or get_engine()
    applied_now: list[str] = []
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            " name TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
        ))
        done = {r[0] for r in conn.execute(text("SELECT name FROM schema_migrations"))}
    for f in migration_files():
        if f.name in done:
            continue
        with engine.begin() as conn:  # one transaction per file
            conn.exec_driver_sql(f.read_text(encoding="utf-8"))
            conn.execute(text("INSERT INTO schema_migrations(name) VALUES (:n)"), {"n": f.name})
        applied_now.append(f.name)
    return applied_now


if __name__ == "__main__":
    applied = run_migrations()
    print("applied:", applied or "nothing (up to date)")
