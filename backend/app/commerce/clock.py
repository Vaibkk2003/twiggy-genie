"""A replaceable clock, so tests can fast-forward time (confirmation expiry, order lifecycle)."""
from datetime import datetime, timezone

_override: datetime | None = None


def now() -> datetime:
    return _override or datetime.now(timezone.utc)


def set_now(value: datetime | None) -> None:
    """Tests only: freeze the clock at `value` (None = real time again)."""
    global _override
    _override = value
