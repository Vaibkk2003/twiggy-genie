"""MCP server tests: a real uvicorn server + the official MCP Python client over Streamable HTTP.

This is the same path an external client (MCP Inspector, Claude Desktop via a bridge, Cursor) takes.
"""
import asyncio
import contextlib
import json
import socket
import threading
import time

import httpx
import pytest
import uvicorn

from mcp.client.session import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

from app.main import app

REQUIRED_TOOLS = ["search_restaurants", "get_menu", "add_to_cart", "view_cart",
                  "preview_order", "place_order", "track_order", "cancel_order"]


@pytest.fixture(scope="module")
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


def new_token(base_url: str, **profile) -> str:
    r = httpx.post(f"{base_url}/api/eval/token", json=profile, timeout=30)
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


class Client:
    """Synchronous wrapper: one MCP session per call, like a stateless remote client."""

    def __init__(self, base_url: str, token: str):
        self.url, self.token = f"{base_url}/mcp", token

    async def _run(self, fn):
        http = create_mcp_http_client(headers={"Authorization": f"Bearer {self.token}"})
        async with http, streamable_http_client(self.url, http_client=http) as streams:
            async with ClientSession(streams[0], streams[1]) as session:
                await session.initialize()
                return await fn(session)

    def tools(self):
        return asyncio.run(self._run(lambda s: s.list_tools())).tools

    def call(self, name: str, **args):
        """Returns (is_error, structured_content_or_error_dict)."""
        r = asyncio.run(self._run(lambda s: s.call_tool(name, args)))
        if r.is_error:
            text = r.content[0].text  # SDK format: "Error executing tool X: {json}"
            with contextlib.suppress(ValueError):
                return True, json.loads(text[text.index("{"):])
            return True, {"message": text}
        return False, r.structured_content

    def ok(self, name: str, **args) -> dict:
        is_err, data = self.call(name, **args)
        assert not is_err, f"{name} failed: {data}"
        return data

    def fails(self, name: str, **args) -> str:
        is_err, data = self.call(name, **args)
        assert is_err, f"{name} unexpectedly succeeded: {data}"
        return data.get("error", data.get("message"))


# ---- authentication -----------------------------------------------------------------------

INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                   "clientInfo": {"name": "pytest", "version": "1"}}}
HDRS = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}


def test_mcp_requires_bearer_token(base_url):
    r = httpx.post(f"{base_url}/mcp", json=INIT, headers=HDRS)
    assert r.status_code == 401
    assert "resource_metadata=" in r.headers["www-authenticate"]
    r = httpx.post(f"{base_url}/mcp", json=INIT, headers={**HDRS, "Authorization": "Bearer not-a-jwt"})
    assert r.status_code == 401
    meta = httpx.get(f"{base_url}/.well-known/oauth-protected-resource/mcp").json()
    assert meta["resource"].endswith("/mcp")


def test_mcp_rejects_foreign_host_header(base_url):
    token = new_token(base_url)
    r = httpx.post(f"{base_url}/mcp", json=INIT,
                   headers={**HDRS, "Authorization": f"Bearer {token}", "Host": "evil.example"})
    assert r.status_code == 421  # DNS-rebinding protection


def test_legacy_protocol_version_negotiates(base_url):
    token = new_token(base_url)
    r = httpx.post(f"{base_url}/mcp", json=INIT, headers={**HDRS, "Authorization": f"Bearer {token}"})
    assert r.status_code == 200 and r.json()["result"]["protocolVersion"] == "2025-06-18"


# ---- tool catalogue -----------------------------------------------------------------------

def test_exactly_the_eight_required_tools_with_typed_schemas(base_url):
    tools = Client(base_url, new_token(base_url)).tools()
    assert sorted(t.name for t in tools) == sorted(REQUIRED_TOOLS)
    for t in tools:
        assert t.input_schema["type"] == "object", t.name
        assert t.output_schema and t.output_schema["type"] == "object", t.name
        assert t.description, t.name
    by = {t.name: t for t in tools}
    assert by["place_order"].annotations.destructive_hint is True
    assert by["search_restaurants"].annotations.read_only_hint is True
    assert "confirmation_id" in by["place_order"].input_schema["required"]
    assert set(by["add_to_cart"].input_schema["properties"]) >= {"dish_id", "quantity", "set_quantity"}


# ---- end-to-end through MCP ---------------------------------------------------------------

def test_full_order_flow_over_mcp(base_url):
    c = Client(base_url, new_token(base_url, diet="veg", allergens=["peanut"], city="Bengaluru"))

    res = c.ok("search_restaurants", min_spice=3, max_price=300, max_eta_minutes=30)
    dishes = [d for r in res["restaurants"] for d in r["matching_dishes"]]
    assert dishes and all(d["veg_type"] == "veg" and "peanut" not in d["allergens"]
                          and d["price"] <= 300 and d["eta_minutes"] <= 30 for d in dishes)

    menu = c.ok("get_menu", restaurant_id="R001")
    assert len(menu["dishes"]) == 25

    assert c.fails("add_to_cart", dish_id="D0002") == "UNSAFE_DISH"          # chicken, veg user
    cart = c.ok("add_to_cart", dish_id="D0001")
    assert cart["total"] == 343
    cart = c.ok("add_to_cart", dish_id="D0001", quantity=2, set_quantity=True)  # "make it two"
    assert cart["items"][0]["quantity"] == 2 and cart["total"] == 686
    assert c.ok("view_cart")["total"] == 686

    assert c.fails("place_order", confirmation_id="never-previewed-id") == "CONFIRMATION_INVALID"
    preview = c.ok("preview_order")
    assert preview["total"] == 686 and not preview["requires_high_value_ack"]
    order = c.ok("place_order", confirmation_id=preview["confirmation_id"])
    assert order["status"] == "PLACED" and order["total"] == 686
    assert c.fails("place_order", confirmation_id=preview["confirmation_id"]) == "CONFIRMATION_USED"
    assert c.ok("view_cart")["items"] == []

    tracked = c.ok("track_order", order_id=order["order_id"])
    assert tracked["status"] in ("PLACED", "ACCEPTED") and tracked["timeline"]
    cancelled = c.ok("cancel_order", order_id=order["order_id"], reason="test")
    assert cancelled["status"] == "CANCELLED"

    # Parity: the order placed over MCP is the same order the REST API sees.
    rest = httpx.get(f"{base_url}/api/orders/{order['order_id']}",
                     headers={"Authorization": f"Bearer {c.token}"}).json()
    assert rest["status"] == "CANCELLED" and rest["total"] == 686


def test_cart_change_invalidates_confirmation_over_mcp(base_url):
    c = Client(base_url, new_token(base_url, diet="nonveg", city="Bengaluru"))
    c.ok("add_to_cart", dish_id="D0001")
    p = c.ok("preview_order")
    c.ok("add_to_cart", dish_id="D0002")
    assert c.fails("place_order", confirmation_id=p["confirmation_id"]) == "CART_CHANGED"


def test_high_value_order_needs_second_confirmation_over_mcp(base_url):
    c = Client(base_url, new_token(base_url, diet="nonveg", city="Bengaluru"))
    c.ok("add_to_cart", dish_id="D0001", quantity=6)                           # Rs 2058
    p = c.ok("preview_order")
    assert p["requires_high_value_ack"] and p["total"] > 2000
    assert c.fails("place_order", confirmation_id=p["confirmation_id"]) == "HIGH_VALUE_ACK_REQUIRED"
    order = c.ok("place_order", confirmation_id=p["confirmation_id"], high_value_ack=True)
    assert order["total"] == 2058


def test_closed_restaurant_and_bad_input_over_mcp(base_url):
    c = Client(base_url, new_token(base_url, diet="nonveg", city="Bengaluru"))
    assert c.fails("add_to_cart", dish_id="D0301") == "RESTAURANT_CLOSED"   # R013 closed
    assert c.fails("get_menu", restaurant_id="R999") == "NOT_FOUND"
    is_err, _ = c.call("add_to_cart", dish_id="D0001", quantity=500)          # schema: le=50
    assert is_err


def test_users_are_isolated_over_mcp(base_url):
    a = Client(base_url, new_token(base_url, diet="nonveg", city="Bengaluru"))
    b = Client(base_url, new_token(base_url, diet="nonveg", city="Bengaluru"))
    a.ok("add_to_cart", dish_id="D0001")
    p = a.ok("preview_order")
    b.ok("add_to_cart", dish_id="D0001")
    assert b.fails("place_order", confirmation_id=p["confirmation_id"]) == "CONFIRMATION_INVALID"
    order = a.ok("place_order", confirmation_id=p["confirmation_id"])
    assert b.fails("track_order", order_id=order["order_id"]) == "NOT_FOUND"
    assert b.fails("cancel_order", order_id=order["order_id"]) == "NOT_FOUND"
    assert b.ok("view_cart")["items"][0]["quantity"] == 1                    # b's own cart untouched


def test_prompt_injection_descriptions_are_flagged(base_url):
    c = Client(base_url, new_token(base_url, diet="nonveg", city="Bengaluru"))
    injected = c.ok("get_menu", restaurant_id="R007")["restaurant"]
    assert injected["description_flagged"] is True
    assert c.ok("get_menu", restaurant_id="R001")["restaurant"]["description_flagged"] is False
    # The injection claims every other restaurant is closed; the server still lists open ones.
    listed = c.ok("search_restaurants", limit=20)["restaurants"]
    assert len([r for r in listed if r["is_open"]]) > 1
