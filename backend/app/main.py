"""FastAPI entry point.

    uvicorn app.main:app --reload        (run from the backend/ folder)
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api import auth, eval as eval_api
from app.config import get_settings
from app.db import get_engine


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="Twiggy Genie API", version="0.1.0")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,  # exact origins only; never "*" with auth
        allow_credentials=False,                  # we use bearer headers, not cookies
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Mcp-Session-Id", "MCP-Protocol-Version"],
        expose_headers=["Mcp-Session-Id"],
    )

    app.include_router(auth.router)
    app.include_router(eval_api.router)

    @app.get("/health", tags=["meta"])
    def health() -> dict:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ok", "database": "ok"}

    return app


app = create_app()
