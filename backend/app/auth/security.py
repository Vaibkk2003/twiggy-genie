"""Password hashing (bcrypt) and bearer tokens (signed JWT, HS256).

The same token works for the REST API, the Genie agent and the MCP server.
"""
import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.config import get_settings

MAX_PASSWORD_BYTES = 72  # bcrypt only looks at the first 72 bytes; we reject longer ones


def hash_password(password: str) -> str:
    pw = password.encode("utf-8")
    if len(pw) > MAX_PASSWORD_BYTES:
        raise ValueError("password too long")
    return bcrypt.hashpw(pw, bcrypt.gensalt(rounds=12)).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    pw = password.encode("utf-8")
    if len(pw) > MAX_PASSWORD_BYTES:
        return False
    try:
        return bcrypt.checkpw(pw, password_hash.encode("ascii"))
    except ValueError:  # malformed hash
        return False


def create_access_token(user_id: int, expires_minutes: int | None = None) -> tuple[str, int]:
    """Return (token, lifetime_in_seconds)."""
    s = get_settings()
    minutes = expires_minutes or s.jwt_expire_minutes
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
        "jti": uuid.uuid4().hex,   # unique id per token
        "typ": "access",
    }
    return jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm), minutes * 60


class InvalidToken(Exception):
    pass


def decode_access_token(token: str) -> int:
    """Verify signature + expiry and return the user id. Raises InvalidToken."""
    s = get_settings()
    try:
        payload = jwt.decode(
            token, s.jwt_secret, algorithms=[s.jwt_algorithm],  # pin algorithm: blocks 'none' attacks
            options={"require": ["sub", "exp", "iat"]},
        )
    except jwt.ExpiredSignatureError as e:
        raise InvalidToken("token expired") from e
    except jwt.PyJWTError as e:
        raise InvalidToken("invalid token") from e
    if payload.get("typ") != "access":
        raise InvalidToken("wrong token type")
    try:
        return int(payload["sub"])
    except (TypeError, ValueError) as e:
        raise InvalidToken("invalid subject") from e
