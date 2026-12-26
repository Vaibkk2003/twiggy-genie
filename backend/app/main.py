"""FastAPI entry point.

    uvicorn app.main:app --reload        (run from the backend/ folder)
"""
import contextlib

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api import agent, auth, commerce, eval as eval_api, groups
from app.commerce.errors import CommerceError
from app.config import get_settings
from app.db import get_engine
from app.mcp_server.server import build_mcp_app


def create_app() -> FastAPI:
    settings = get_settings()
    mcp, mcp_app = build_mcp_app()

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI):
        # A mounted sub-app's own lifespan does not run, so start the MCP session manager here.
        async with mcp.session_manager.run():
            yield

    app = FastAPI(title="Twiggy Genie API", version="0.3.0", lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,  # exact origins only; never "*" with auth
        allow_credentials=False,                  # we use bearer headers, not cookies
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Mcp-Session-Id", "MCP-Protocol-Version"],
        expose_headers=["Mcp-Session-Id"],
    )

    app.include_router(auth.router)
    app.include_router(eval_api.router)
    app.include_router(commerce.router)
    app.include_router(groups.router)
    app.include_router(agent.router)

    @app.exception_handler(CommerceError)
    async def commerce_error(_: Request, exc: CommerceError) -> JSONResponse:
        # Business-rule refusals: stable code + message (+ details), e.g. 422 UNSAFE_DISH
        return JSONResponse(status_code=exc.http_status, content=exc.to_dict())

    @app.get("/health", tags=["meta"])
    def health() -> dict:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ok", "database": "ok"}

    # MCP server: POST /mcp (Streamable HTTP) + /.well-known/oauth-protected-resource/mcp.
    # Mounted last at "/" so every /api route above is matched first.
    app.mount("/", mcp_app)
    return app


app = create_app()
