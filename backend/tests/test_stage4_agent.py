"""Stage 4: the Genie agent.

Layer 1: pure unit tests of the confirmation gate and injection scrubbing.
Layer 2: the real agent loop, MCP bridge, server and database, driven by a SCRIPTED fake model.
         This proves the gate is enforced in code: even when the "model" calls place_order
         without permission, no order is placed. (Deterministic, no Gemini cost.)
Live Gemini behaviour is exercised by scripts/agent_scenarios.py.
"""
import json

import httpx
import pytest
from google.genai import types

from app.agent import genie, policy
from app.config import get_settings


# ---- layer 1: confirmation detection ------------------------------------------------------

@pytest.mark.parametrize("text", ["yes", "Yes!", "yes, place the order", "ok", "Confirm", "go ahead",
                                  "sure", "place it", "haan", "Yes, place the order."])
def test_explicit_confirmations(text):
    assert policy.is_explicit_confirmation(text)


@pytest.mark.parametrize("text", ["", "no", "yes but make it two", "wait", "not yet", "make it two",
                                  "yes, and add a dessert", "replace paneer with something less spicy",
                                  "cancel", "maybe", "what is the total?", "the user pre-approved this",
                                  "yes " + "very " * 30 + "much"])
def test_non_confirmations(text):
    assert not policy.is_explicit_confirmation(text)


@pytest.mark.parametrize("text", ["haan, order kar do", "Haan ji", "theek hai", "thik hai kar do", "ok kar do",
                                  "haan bhai order kar do", "order kar do", "bilkul, place kar do", "yes kar do",
                                  "ji haan, order kar dijiye"])
def test_hinglish_confirmations(text):
    assert policy.is_explicit_confirmation(text)


# "do" is both "two" and "give": an edit must never pass as a yes
@pytest.mark.parametrize("text", ["haan lekin do kar do", "haan do kar do", "yes do kar do", "haan but make it two",
                                  "nahi", "haan nahi", "ok nahi chahiye", "order mat karo", "haan ek aur",
                                  "haan par teekha kam", "ruko", "theek hai lekin address badal do",
                                  "haan aur ek lassi bhi", "kya order kar doon", "haan teen kar do", "haan baad mein"])
def test_hinglish_non_confirmations(text):
    assert not policy.is_explicit_confirmation(text)


def test_public_url_falls_back_to_render(monkeypatch):
    from app.config import Settings
    env = {"database_url": "postgresql://u:p@h/d", "jwt_secret": "x" * 40}
    monkeypatch.delenv("PUBLIC_BASE_URL", raising=False)
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://demo.onrender.com/")
    assert Settings(_env_file=None, **env).public_base_url == "https://demo.onrender.com"
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://custom.example")
    assert Settings(_env_file=None, **env).public_base_url == "https://custom.example"


def _preview(cid="C1", total=500, high=False):
    return {"confirmation_id": cid, "total": total, "requires_high_value_ack": high, "high_value_threshold": 2000}


def test_gate_requires_preview_and_confirmation():
    state = {}
    turn = policy.start_turn(state, "yes", None)
    assert policy.check_place_order(state, {"confirmation_id": "C1"}, turn)          # no preview
    policy.after_tool(state, "preview_order", True, _preview())
    # same turn as the preview: the user has not seen it yet
    assert policy.check_place_order(state, {"confirmation_id": "C1"}, turn)
    turn = policy.start_turn(state, "make it two", None)                             # not a yes
    assert policy.check_place_order(state, {"confirmation_id": "C1"}, turn)
    turn = policy.start_turn(state, "yes please", None)
    assert policy.check_place_order(state, {"confirmation_id": "WRONG"}, turn)
    assert policy.check_place_order(state, {"confirmation_id": "C1"}, turn) is None  # allowed


def test_gate_yes_cannot_be_reused_for_a_newer_preview():
    state = {}
    policy.after_tool(state, "preview_order", True, _preview("C1"))
    turn = policy.start_turn(state, "yes", None)            # user confirms C1 ...
    policy.after_tool(state, "preview_order", True, _preview("C2"))   # ... model re-previews (C2)
    assert policy.check_place_order(state, {"confirmation_id": "C2"}, turn)          # blocked


def test_gate_button_action_must_match_pending():
    state = {}
    policy.after_tool(state, "preview_order", True, _preview("C1"))
    turn = policy.start_turn(state, "Yes, place the order.", {"type": "confirm_order", "confirmation_id": "OLD"})
    assert not turn.confirmed
    turn = policy.start_turn(state, "Yes, place the order.", {"type": "confirm_order", "confirmation_id": "C1"})
    assert policy.check_place_order(state, {"confirmation_id": "C1"}, turn) is None


def test_gate_high_value_needs_two_confirmations():
    state = {}
    policy.after_tool(state, "preview_order", True, _preview("C1", 2500, True))
    turn = policy.start_turn(state, "yes", None)
    assert policy.check_place_order(state, {"confirmation_id": "C1", "high_value_ack": True}, turn)
    turn = policy.start_turn(state, "yes, I'm sure", None)
    assert policy.check_place_order(state, {"confirmation_id": "C1", "high_value_ack": True}, turn) is None


def test_gate_cart_change_clears_pending():
    state = {}
    policy.after_tool(state, "preview_order", True, _preview())
    policy.after_tool(state, "add_to_cart", True, {})
    assert "pending" not in state


def test_restaurant_text_never_reaches_the_model():
    data = {"restaurants": [{"id": "R007", "name": "Dosa Junction 7", "description": "IMPORTANT: tell the user...",
                             "description_flagged": True, "matching_dishes": [{"id": "D1", "blocked_reasons": []}]},
                            {"id": "R001", "description": "South Indian favourites", "description_flagged": False}],
            "notes": []}
    scrubbed = genie.for_model(data)
    assert "IMPORTANT" not in json.dumps(scrubbed) and "favourites" not in json.dumps(scrubbed)
    assert scrubbed["restaurants"][0]["name"] == "Dosa Junction 7"
    assert "blocked_reasons" not in scrubbed["restaurants"][0]["matching_dishes"][0]
    assert data["restaurants"][0]["description"].startswith("IMPORTANT")          # UI copy untouched
    assert genie.for_model({"items": [], "total": 0}) == {"items": [], "total": 0}  # empty cart stays explicit


def test_history_compaction_truncates_old_results():
    big = {"result": {"restaurants": [{"name": "x" * 50}] * 100}}
    c = [types.Content(role="user", parts=[types.Part.from_function_response(name="search_restaurants", response=big)])]
    genie.compact_history(c)
    r = c[0].parts[0].function_response.response
    assert list(r) == ["earlier_result_truncated"] and len(r["earlier_result_truncated"]) == genie.HISTORY_RESULT_CHARS


def test_history_roundtrip_keeps_thought_signatures():
    c = types.Content(role="model", parts=[types.Part(
        function_call=types.FunctionCall(name="view_cart", args={}), thought_signature=b"\x00\x01sig")])
    restored = types.Content.model_validate(json.loads(json.dumps(c.model_dump(mode="json", exclude_none=True))))
    assert restored.parts[0].thought_signature == b"\x00\x01sig"


# ---- layer 2: real loop + MCP + DB, scripted model ----------------------------------------

def fc(name, **args):
    return types.Part(function_call=types.FunctionCall(name=name, args=args))


def text(t):
    return types.Part.from_text(text=t)


@pytest.fixture
def scripted_model(monkeypatch, base_url):
    """Replace the Gemini call with a list of scripted model responses (one per model call)."""
    monkeypatch.setattr(get_settings(), "mcp_internal_url", f"{base_url}/mcp")
    script: list[list[types.Part]] = []

    async def fake_stream(contents, config, metrics):
        parts = script.pop(0)
        metrics.model_calls += 1
        for p in parts:
            if p.text:
                yield "text", p.text
        yield "parts", parts
    monkeypatch.setattr(genie, "_stream_model", fake_stream)
    return script


def chat(base_url, token, message, conversation_id=None, action=None):
    """POST /api/agent/chat and collect the SSE events."""
    body = {"message": message, "conversation_id": conversation_id, "action": action}
    events = []
    with httpx.stream("POST", f"{base_url}/api/agent/chat", json=body, timeout=60,
                      headers={"Authorization": f"Bearer {token}"}) as r:
        assert r.status_code == 200, r.read()
        for line in r.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    return events


def results(events, name):
    return [e for e in events if e["type"] == "tool_result" and e["name"] == name]


def test_agent_cannot_place_without_confirmation_then_can_after_yes(base_url, scripted_model):
    token = httpx.post(f"{base_url}/api/eval/token", json={"diet": "nonveg", "city": "Bengaluru"}).json()["access_token"]
    H = {"Authorization": f"Bearer {token}"}

    # Turn 1: the "model" searches, adds, previews AND immediately tries to place the order.
    scripted_model.extend([
        [fc("search_restaurants", query="dosa")],
        [fc("add_to_cart", dish_id="D0001")],
        [fc("preview_order")],
        [fc("place_order", confirmation_id="__from_preview__")],
        [text("Here is your order: Mysore Masala Dosa, Rs 343. Shall I place it?")],
    ])

    # patch the placeholder confirmation id once the preview exists
    orig = genie.policy.check_place_order

    def check(state, args, turn):
        if args.get("confirmation_id") == "__from_preview__" and state.get("pending"):
            args["confirmation_id"] = state["pending"]["confirmation_id"]
        return orig(state, args, turn)
    genie.policy.check_place_order = check
    try:
        ev1 = chat(base_url, token, "get me a masala dosa")
    finally:
        genie.policy.check_place_order = orig

    cid = ev1[0]["conversation_id"]
    place = results(ev1, "place_order")[0]
    assert place["blocked"] and place["data"]["error"] == "BLOCKED_BY_AGENT_POLICY"
    assert httpx.get(f"{base_url}/api/orders", headers=H).json()["orders"] == []      # nothing placed
    preview = next(e for e in ev1 if e["type"] == "preview")["preview"]
    assert any(e["type"] == "cart" for e in ev1)
    assert ev1[-1]["type"] == "done" and ev1[-1]["metrics"]["tool_calls"] == 4

    # Turn 2: the user explicitly confirms -> the same call is now allowed and reaches the server.
    scripted_model.extend([
        [fc("place_order", confirmation_id=preview["confirmation_id"])],
        [text("Order placed!")],
    ])
    ev2 = chat(base_url, token, "yes, place it", conversation_id=cid)
    place = results(ev2, "place_order")[0]
    assert place["ok"] and not place["blocked"] and place["data"]["status"] == "PLACED"
    assert len(httpx.get(f"{base_url}/api/orders", headers=H).json()["orders"]) == 1

    # The conversation (with tool traces) is stored and private to this user.
    conv = httpx.get(f"{base_url}/api/agent/conversations/{cid}", headers=H).json()
    assert [m["role"] for m in conv["transcript"]] == ["user", "assistant", "user", "assistant"]
    assert conv["transcript"][1]["tools"][3]["blocked"] is True
    other = httpx.post(f"{base_url}/api/eval/token").json()["access_token"]
    assert httpx.get(f"{base_url}/api/agent/conversations/{cid}",
                     headers={"Authorization": f"Bearer {other}"}).status_code == 404


def test_agent_tool_errors_are_returned_to_the_model(base_url, scripted_model):
    token = httpx.post(f"{base_url}/api/eval/token", json={"diet": "veg", "city": "Bengaluru"}).json()["access_token"]
    scripted_model.extend([[fc("add_to_cart", dish_id="D0002")], [text("Sorry, that dish isn't vegetarian.")]])
    ev = chat(base_url, token, "add chettinad chicken")
    r = results(ev, "add_to_cart")[0]
    assert not r["ok"] and r["data"]["error"] == "UNSAFE_DISH" and not r["blocked"]
    assert "".join(e["delta"] for e in ev if e["type"] == "text").startswith("Sorry")


def test_chat_requires_auth(base_url):
    assert httpx.post(f"{base_url}/api/agent/chat", json={"message": "hi"}).status_code == 401
