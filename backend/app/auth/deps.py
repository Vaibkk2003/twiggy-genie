"""Resolve the authenticated user from an `Authorization: Bearer <token>` header."""
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session, selectinload

from app.auth.security import InvalidToken, decode_access_token
from app.db import get_db
from app.models import User

_bearer = HTTPBearer(auto_error=False)


def user_from_token(db: Session, token: str) -> User:
    """Shared by the REST API and (later) the MCP server. Raises InvalidToken."""
    user_id = decode_access_token(token)
    user = db.get(User, user_id, options=[selectinload(User.addresses)])
    if user is None:  # token is valid but the user was deleted
        raise InvalidToken("user not found")
    return user


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    if creds is None or creds.scheme.lower() != "bearer":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token",
                            headers={"WWW-Authenticate": "Bearer"})
    try:
        return user_from_token(db, creds.credentials)
    except InvalidToken as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(e),
                            headers={"WWW-Authenticate": "Bearer"}) from e
