"""Genie: a Gemini function-calling loop whose tools are our MCP server's tools.

One user message = one call to run_turn(), an async generator of UI events:
  text        {"delta"}                       streamed assistant text
  tool_call   {"id","name","args"}            the model asked for a tool
  tool_result {"id","name","ok","data","duration_ms","blocked"}
  cart        {"cart"}  preview {"preview"}  order {"order"}   (for the live cart / confirm UI)
  done        {"metrics"}                     latency, tool calls, tokens, cost estimate
  error       {"message"}
The caller persists `conv.contents` (Gemini history), `conv.state` (gate) and the transcript afterwards.
"""
import asyncio
import copy
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.agent import policy
from app.agent.mcp_bridge import MCPBridge
from app.agent.prompts import system_prompt
from app.config import get_settings

CONFIRM_BUTTON_TEXT = "Yes, place the order."
RETRYABLE = (genai_errors.ServerError, ConnectionError, TimeoutError, asyncio.TimeoutError)


@dataclass
class ConversationData:
    contents: list[dict] = field(default_factory=list)   # serialised types.Content
    state: dict = field(default_factory=dict)


@dataclass
class Metrics:
    model_calls: int = 0
    tool_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    thinking_tokens: int = 0
    retries: int = 0
    started: float = field(default_factory=time.perf_counter)

    def to_dict(self) -> dict:
        s = get_settings()
        cost = None
        if s.gemini_price_input_per_m or s.gemini_price_output_per_m:
            cost = round(self.input_tokens / 1e6 * s.gemini_price_input_per_m +
                         (self.output_tokens + self.thinking_tokens) / 1e6 * s.gemini_price_output_per_m, 6)
        return {"latency_ms": int((time.perf_counter() - self.started) * 1000), "model": s.gemini_model,
                "model_calls": self.model_calls, "tool_calls": self.tool_calls,
                "input_tokens": self.input_tokens, "output_tokens": self.output_tokens,
                "thinking_tokens": self.thinking_tokens, "retries": self.retries, "est_cost_usd": cost}


_client: genai.Client | None = None


def gemini() -> genai.Client:
    global _client
    if _client is None:
        s = get_settings()
        if not s.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured")
        _client = genai.Client(api_key=s.gemini_api_key,
                               http_options=types.HttpOptions(timeout=s.gemini_timeout_seconds * 1000))
    return _client


def function_declarations(mcp_tools: list[Any]) -> list[types.FunctionDeclaration]:
    """MCP tool definitions -> Gemini function declarations (JSON Schema passed through as-is)."""
    return [types.FunctionDeclaration(name=t.name, description=t.description or "",
                                      parameters_json_schema=t.input_schema) for t in mcp_tools]


# Fields the model never needs. Dropping them cuts tokens (cost, latency) and keeps all restaurant
# free text away from the model: descriptions are untrusted and may hold prompt injections.
_HIDDEN_FROM_MODEL = {"description", "description_flagged", "jain_friendly", "prep_minutes", "restaurant_id",
                      "open_hours", "price_band", "distance_km", "lat", "lng", "timeline", "filters", "city",
                      "expires_at", "high_value_threshold", "placed_at", "estimated_delivery_at", "id_"}
HISTORY_RESULT_CHARS = 1500  # tool results from earlier turns are truncated to this many characters


def for_model(data: dict) -> dict:
    """What the MODEL sees of a tool result: compact, and without any restaurant free text.
    The UI still receives the full result."""
    def scrub(x: Any) -> Any:
        if isinstance(x, dict):
            return {k: scrub(v) for k, v in x.items()
                    if k not in _HIDDEN_FROM_MODEL and v is not None and v != [] or k in ("items", "restaurants")}
        if isinstance(x, list):
            return [scrub(v) for v in x]
        return x
    return scrub(copy.deepcopy(data))


def compact_history(contents: list[types.Content]) -> None:
    """Shrink tool results from earlier turns (the model can call the tool again if it needs detail)."""
    for c in contents:
        for p in c.parts or []:
            fr = p.function_response
            if fr and fr.response:
                text = json.dumps(fr.response, ensure_ascii=False, separators=(",", ":"))
                if len(text) > HISTORY_RESULT_CHARS:
                    fr.response = {"earlier_result_truncated": text[:HISTORY_RESULT_CHARS]}


def _is_rate_limit(e: Exception) -> bool:
    return isinstance(e, genai_errors.ClientError) and getattr(e, "code", None) == 429


def user_error(e: Exception) -> str:
    """What the user reads. Details stay in the server log."""
    if _is_rate_limit(e):
        if "PerDay" in str(e):
            return "Genie has reached today's AI limit, so chat is paused until it resets. Your cart is saved."
        return "Genie is very busy right now. Please wait a minute and try again. Your cart is saved."
    return "Genie hit a problem and didn't finish that. Please try again."


async def _stream_model(contents: list[types.Content], config: types.GenerateContentConfig, metrics: Metrics):
    """One model call with retries on transient failures. Yields ("text", str) and finally ("parts", list)."""
    s = get_settings()
    for attempt in range(3):
        parts: list[types.Part] = []
        emitted = False
        try:
            stream = await gemini().aio.models.generate_content_stream(
                model=s.gemini_model, contents=contents, config=config)
            usage = None
            async for chunk in stream:
                usage = chunk.usage_metadata or usage
                cand = chunk.candidates[0] if chunk.candidates else None
                for p in (cand.content.parts if cand and cand.content and cand.content.parts else []):
                    parts.append(p)
                    if p.text and not p.thought:
                        emitted = True
                        yield "text", p.text
            metrics.model_calls += 1
            if usage:
                metrics.input_tokens += usage.prompt_token_count or 0
                metrics.output_tokens += usage.candidates_token_count or 0
                metrics.thinking_tokens += usage.thoughts_token_count or 0
            yield "parts", parts
            return
        except RETRYABLE + (genai_errors.ClientError,) as e:
            is_rate_limit = _is_rate_limit(e)
            daily = is_rate_limit and "PerDay" in str(e)  # waiting a few seconds won't help
            if emitted or attempt == 2 or daily or not (isinstance(e, RETRYABLE) or is_rate_limit):
                raise
            metrics.retries += 1
            await asyncio.sleep(2 * (attempt + 1) * (3 if is_rate_limit else 1))


async def run_turn(*, token: str, profile: dict, conv: ConversationData, message: str,
                   action: dict | None = None, voice: bool = False) -> AsyncIterator[dict]:
    s = get_settings()
    metrics = Metrics()
    turn = policy.start_turn(conv.state, message, action)
    contents = [types.Content.model_validate(c) for c in conv.contents]
    history_len = len(contents)
    compact_history(contents)
    hint = policy.confirmation_hint(conv.state, turn)
    contents.append(types.Content(role="user", parts=[types.Part.from_text(text=t) for t in (message, hint) if t]))

    try:
        async with MCPBridge(token) as mcp:
            thinking = types.ThinkingConfig(thinking_level=s.gemini_thinking_level) if s.gemini_thinking_level else None
            config = types.GenerateContentConfig(
                system_instruction=system_prompt(profile, voice=voice),
                tools=[types.Tool(function_declarations=function_declarations(mcp.tools))],
                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                thinking_config=thinking,
                temperature=0.2,
            )
            for _step in range(s.agent_max_steps):
                parts: list[types.Part] = []
                async for kind, value in _stream_model(contents, config, metrics):
                    if kind == "text":
                        yield {"type": "text", "delta": value}
                    else:
                        parts = value
                contents.append(types.Content(role="model", parts=parts or [types.Part.from_text(text="")]))
                calls = [p.function_call for p in parts if p.function_call]
                if not calls:
                    break

                responses: list[types.Part] = []
                for fc in calls:
                    call_id = fc.id or uuid.uuid4().hex[:12]
                    args = dict(fc.args or {})
                    yield {"type": "tool_call", "id": call_id, "name": fc.name, "args": args}
                    metrics.tool_calls += 1

                    blocked = policy.check_place_order(conv.state, args, turn) if fc.name == "place_order" else None
                    if blocked:
                        ok, data, ms = False, {"error": "BLOCKED_BY_AGENT_POLICY", "message": blocked}, 0
                    else:
                        out = await mcp.call(fc.name, args)
                        ok, data, ms = out.ok, out.data, out.duration_ms
                        policy.after_tool(conv.state, fc.name, ok, data)

                    yield {"type": "tool_result", "id": call_id, "name": fc.name, "ok": ok, "data": data,
                           "duration_ms": ms, "blocked": bool(blocked)}
                    if ok and fc.name in ("add_to_cart", "view_cart"):
                        yield {"type": "cart", "cart": data}
                    elif ok and fc.name == "preview_order":
                        yield {"type": "preview", "preview": data}
                    elif ok and fc.name in ("place_order", "track_order", "cancel_order"):
                        yield {"type": "order", "order": data}
                        if fc.name == "place_order":
                            yield {"type": "cart", "cart": None}  # cart was emptied

                    payload = {"result": for_model(data)} if ok else {"error": data}
                    responses.append(types.Part.from_function_response(name=fc.name, response=payload))
                    if fc.id:
                        responses[-1].function_response.id = fc.id
                contents.append(types.Content(role="user", parts=responses))
            else:
                yield {"type": "text", "delta": "\n\n(I stopped after too many steps. Could you rephrase or narrow it down?)"}
    except Exception as e:  # surface a clean error to the UI; details go to the server log
        logging.getLogger("genie").exception("agent turn failed")
        # Roll back this turn's partial history (a tool call without its response would break the
        # next request), keeping the user's message and a short note so context isn't lost.
        contents = contents[:history_len] + [
            types.Content(role="user", parts=[types.Part.from_text(text=message)]),
            types.Content(role="model", parts=[types.Part.from_text(
                text="(Sorry, I hit a technical problem on that request and did not finish it.)")]),
        ]
        yield {"type": "error", "message": user_error(e), "code": 429 if _is_rate_limit(e) else 500}

    conv.contents = [c.model_dump(mode="json", exclude_none=True) for c in contents]
    yield {"type": "done", "metrics": metrics.to_dict()}
