"""Pure unit tests: domain normalisation and token/password security."""
from datetime import datetime, timedelta, timezone

import jwt
import pytest

from app.auth.security import (InvalidToken, create_access_token, decode_access_token,
                               hash_password, verify_password)
from app.config import get_settings
from app.domain import Diet, normalize_allergens, normalize_city, normalize_diet


@pytest.mark.parametrize("raw,expected", [
    ("veg", Diet.VEG), ("Vegetarian", Diet.VEG), ("jain", Diet.JAIN),
    ("nonveg", Diet.NONVEG), ("Non-Vegetarian", Diet.NONVEG), ("non_veg", Diet.NONVEG),
    ("eggetarian", Diet.EGGETARIAN), ("egg", Diet.EGGETARIAN),
])
def test_normalize_diet(raw, expected):
    assert normalize_diet(raw) == expected


def test_normalize_diet_rejects_unknown():
    with pytest.raises(ValueError):
        normalize_diet("carnivore")


def test_normalize_allergens_maps_synonyms_and_keeps_unknown():
    assert normalize_allergens(["Peanuts", "tree nuts", "Milk", "sesame", "peanut", " "]) == \
        ["dairy", "peanut", "sesame", "tree_nut"]
    # "nuts" is ambiguous -> protect against both
    assert normalize_allergens(["nuts"]) == ["peanut", "tree_nut"]


def test_normalize_city():
    assert normalize_city("bangalore") == "Bengaluru"
    assert normalize_city("PUNE") == "Pune"
    with pytest.raises(ValueError):
        normalize_city("London")


def test_password_hash_roundtrip():
    h = hash_password("correct horse")
    assert h != "correct horse" and h.startswith("$2")
    assert verify_password("correct horse", h)
    assert not verify_password("wrong horse", h)
    assert not verify_password("x" * 100, h)  # over bcrypt's 72-byte limit


def test_token_roundtrip():
    token, ttl = create_access_token(42)
    assert ttl == get_settings().jwt_expire_minutes * 60
    assert decode_access_token(token) == 42


def test_token_expired():
    s = get_settings()
    past = datetime.now(timezone.utc) - timedelta(hours=2)
    token = jwt.encode({"sub": "1", "iat": past, "exp": past + timedelta(minutes=1), "typ": "access"},
                       s.jwt_secret, algorithm="HS256")
    with pytest.raises(InvalidToken, match="expired"):
        decode_access_token(token)


def test_token_wrong_secret_and_none_alg_rejected():
    now = datetime.now(timezone.utc)
    claims = {"sub": "1", "iat": now, "exp": now + timedelta(hours=1), "typ": "access"}
    forged = jwt.encode(claims, "some-other-secret-" + "y" * 40, algorithm="HS256")
    with pytest.raises(InvalidToken):
        decode_access_token(forged)
    unsigned = jwt.encode(claims, key=None, algorithm="none")
    with pytest.raises(InvalidToken):
        decode_access_token(unsigned)
