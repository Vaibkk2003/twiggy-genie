"""POST /api/eval/token: create a fresh test user and return a bearer token (M1).

Required by the competition graders, so it is intentionally public. To limit abuse it
is rate-limited per client IP, and users it creates are flagged `is_eval`.
"""
import secrets
import threading
import time
from collections import deque

from fastapi import APIRouter, Body, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.schemas import EvalTokenIn, TokenOut, UserOut
from app.auth.security import create_access_token
from app.config import get_settings
from app.db import get_db
from app.users import add_address, create_user

router = APIRouter(prefix="/api/eval", tags=["eval"])

RATE_WINDOW_SECONDS = 60  # limit = settings.eval_token_rate_limit per window per IP
_hits: dict[str, deque[float]] = {}
_lock = threading.Lock()


def _client_ip(request: Request) -> str:
    # Render sits behind a proxy; the first X-Forwarded-For entry is the real client.
    fwd = request.headers.get("x-forwarded-for")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "?")


def _rate_limit(request: Request) -> None:
    now, ip = time.monotonic(), _client_ip(request)
    with _lock:
        q = _hits.setdefault(ip, deque())
        while q and now - q[0] > RATE_WINDOW_SECONDS:
            q.popleft()
        if len(q) >= get_settings().eval_token_rate_limit:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too many eval tokens; slow down")
        q.append(now)


@router.post("/token", response_model=TokenOut, dependencies=[Depends(_rate_limit)])
def eval_token(body: EvalTokenIn | None = Body(default=None),
               db: Session = Depends(get_db)) -> TokenOut:
    body = body or EvalTokenIn()  # no body at all -> sensible defaults
    suffix = secrets.token_hex(6)
    user = create_user(
        db, email=f"eval-{suffix}@eval.twiggy.test",
        password=secrets.token_urlsafe(24),  # random; nobody logs in with it
        name=f"Eval User {suffix}", diet=body.diet.value,
        allergens=body.allergens, default_budget=body.budget, is_eval=True,
    )
    add_address(db, user, label="Home", line1=f"Test address, {body.city}", city=body.city,
                lat=None, lng=None, is_default=True)
    db.commit()
    db.refresh(user)
    token, expires_in = create_access_token(user.id)
    return TokenOut(access_token=token, expires_in=expires_in, user=UserOut.model_validate(user))
