"""Test setup: point the app at a THROWAWAY database, rebuild it, seed it.

Safety: the tests drop tables, so they only run when TEST_DATABASE_URL is set and is
different from the DATABASE_URL in backend/.env (your real Neon database).
"""
import os
import socket
import threading
import time

import pytest
from dotenv import dotenv_values

from app.config import BACKEND_DIR

_test_url = os.environ.get("TEST_DATABASE_URL")
if not _test_url:
    pytest.exit("Set TEST_DATABASE_URL to a disposable Postgres database (see README).", 2)
if _test_url == dotenv_values(BACKEND_DIR / ".env").get("DATABASE_URL"):
    pytest.exit("TEST_DATABASE_URL must not be your real DATABASE_URL.", 2)

os.environ["DATABASE_URL"] = _test_url  # env vars override backend/.env
os.environ.setdefault("JWT_SECRET", "test-secret-" + "x" * 40)
os.environ["EVAL_TOKEN_RATE_LIMIT"] = "100000"  # tests create many users quickly

import uvicorn  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.db import get_engine  # noqa: E402
from app.main import app  # noqa: E402
from app.migrate import run_migrations  # noqa: E402
from app.seed import seed  # noqa: E402

ALL_TABLES = ["group_items", "group_members", "group_orders", "conversations", "orders", "confirmations", "cart_items", "addresses", "users", "dishes",
              "restaurants", "schema_migrations"]


@pytest.fixture(scope="session", autouse=True)
def database():
    engine = get_engine()
    with engine.begin() as conn:
        for t in ALL_TABLES:
            conn.execute(text(f"DROP TABLE IF EXISTS {t} CASCADE"))
    run_migrations(engine)
    seed(engine)
    yield engine


@pytest.fixture(autouse=True)
def real_clock():
    """Every test starts (and ends) on real time; tests may freeze it with clock.set_now."""
    from app.commerce import clock
    clock.set_now(None)
    yield
    clock.set_now(None)


@pytest.fixture
def make_user(client):
    """Factory: make_user(diet=..., allergens=[...], city=..., budget=...) -> auth headers."""
    def _make(**profile):
        r = client.post("/api/eval/token", json=profile)
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}
    return _make


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def eval_user(client):
    """A fresh user + auth header, via the public eval endpoint."""
    r = client.post("/api/eval/token", json={"diet": "veg", "allergens": ["peanut"], "city": "Pune"})
    assert r.status_code == 200, r.text
    data = r.json()
    return data["user"], {"Authorization": f"Bearer {data['access_token']}"}


@pytest.fixture(scope="session")
def base_url(database):
    """Run the real ASGI app (REST + /mcp) on a free local port for this module."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.1)
    assert server.started, "uvicorn did not start"
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)
