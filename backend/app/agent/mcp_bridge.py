"""The Genie agent's connection to our own MCP server.

The agent is an ordinary MCP client: it calls http://127.0.0.1:<port>/mcp with the logged-in user's
bearer token. So the web agent and external clients (Claude Desktop, Cursor...) run exactly the
same tools, auth and guardrails; there is no private shortcut into the commerce layer.
"""
import json
import os
import time
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from typing import Any

from mcp.client.session import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

from app.config import get_settings


def internal_mcp_url() -> str:
    s = get_settings()
    if s.mcp_internal_url:
        return s.mcp_internal_url
    return f"http://127.0.0.1:{os.environ.get('PORT', '8000')}/mcp"  # Render sets PORT


@dataclass
class ToolOutcome:
    ok: bool
    data: dict[str, Any] = field(default_factory=dict)  # structured result, or {"error","message",...}
    duration_ms: int = 0


def parse_tool_error(text: str) -> dict[str, Any]:
    """The SDK formats errors as 'Error executing tool X: {json}'; recover the JSON when present."""
    if "{" in text:
        try:
            return json.loads(text[text.index("{"):])
        except ValueError:
            pass
    return {"error": "TOOL_ERROR", "message": text}


class MCPBridge:
    def __init__(self, token: str, url: str | None = None):
        self.token, self.url = token, url or internal_mcp_url()
        self._stack: AsyncExitStack | None = None
        self.session: ClientSession | None = None
        self.tools: list[Any] = []

    async def __aenter__(self) -> "MCPBridge":
        self._stack = AsyncExitStack()
        http = await self._stack.enter_async_context(
            create_mcp_http_client(headers={"Authorization": f"Bearer {self.token}"}))
        streams = await self._stack.enter_async_context(streamable_http_client(self.url, http_client=http))
        self.session = await self._stack.enter_async_context(ClientSession(streams[0], streams[1]))
        await self.session.initialize()
        self.tools = (await self.session.list_tools()).tools
        return self

    async def __aexit__(self, *exc) -> None:
        if self._stack:
            await self._stack.aclose()

    async def call(self, name: str, args: dict[str, Any]) -> ToolOutcome:
        assert self.session is not None
        t = time.perf_counter()
        try:
            r = await self.session.call_tool(name, args)
        except Exception as e:  # transport/validation failure: report it to the model, don't crash
            return ToolOutcome(False, {"error": "TOOL_CALL_FAILED", "message": str(e)[:500]},
                               int((time.perf_counter() - t) * 1000))
        ms = int((time.perf_counter() - t) * 1000)
        if r.is_error:
            text = " ".join(getattr(c, "text", "") for c in r.content)
            return ToolOutcome(False, parse_tool_error(text), ms)
        return ToolOutcome(True, r.structured_content or {}, ms)
