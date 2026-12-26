"""Application settings, read from environment variables (and backend/.env locally).

pydantic-settings maps each field to an env var of the same name (case-insensitive),
validates its type, and fails fast at startup if a required one is missing.
"""
import os
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent  # .../backend
REPO_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    database_url: str
    jwt_secret: str
    jwt_expire_minutes: int = 1440
    jwt_algorithm: str = "HS256"

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"

    cors_origins: str = "http://localhost:3000"
    public_base_url: str = "http://localhost:8000"

    high_value_threshold: int = 2000
    confirmation_ttl_seconds: int = 300

    # Genie agent
    mcp_internal_url: str = ""          # default: http://127.0.0.1:$PORT/mcp (the agent is an MCP client)
    gemini_thinking_level: str = "low"  # minimal | low | medium | high ("" = model default)
    agent_max_steps: int = 10           # model calls per user message
    gemini_timeout_seconds: int = 90
    # USD per 1M tokens, for the cost ESTIMATE in metrics/eval (0 = unknown, cost reported as null)
    gemini_price_input_per_m: float = 0.0
    gemini_price_output_per_m: float = 0.0

    # POST /api/eval/token requests allowed per client IP per minute
    eval_token_rate_limit: int = 60

    @field_validator("database_url")
    @classmethod
    def normalize_db_url(cls, v: str) -> str:
        # Neon hands out "postgresql://..." or "postgres://...". SQLAlchemy needs the
        # driver named explicitly, otherwise it looks for psycopg2 (not installed).
        if "PASTE_YOUR" in v:
            raise ValueError("DATABASE_URL in backend/.env is still the placeholder")
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v

    @field_validator("jwt_secret")
    @classmethod
    def strong_secret(cls, v: str) -> str:
        if len(v) < 32 or v == "change-me":
            raise ValueError("JWT_SECRET must be a random string of at least 32 characters")
        return v

    @model_validator(mode="after")
    def public_url_on_render(self) -> "Settings":
        # Render sets RENDER_EXTERNAL_URL; without it /mcp would reject its own public hostname.
        if "public_base_url" not in self.model_fields_set and os.environ.get("RENDER_EXTERNAL_URL"):
            self.public_base_url = os.environ["RENDER_EXTERNAL_URL"].rstrip("/")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
