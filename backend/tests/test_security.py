"""This module contains tests for password hashing and tokens."""

from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app import security
from app.config import (
    ACCESS_TOKEN_EXPIRY_MINUTES,
    JWT_ALGORITHM,
    JWT_SECRET,
    REFRESH_TOKEN_EXPIRY_DAYS,
)


# Names that start with an underscore are helpers, not tests.
def _encode(payload: dict, key: str = JWT_SECRET, algorithm: str = JWT_ALGORITHM):
    """Build a token by hand, so tests can deliberately make bad ones."""
    return jwt.encode(payload, key, algorithm=algorithm)


def _in(minutes: int) -> datetime:
    return datetime.now(UTC) + timedelta(minutes=minutes)


# --- Passwords -------------------------------------------------------------


def test_hash_is_argon2id_and_not_the_plaintext():
    hashed = security.hash_password("secret")
    assert hashed.startswith("$argon2id$")
    assert "secret" not in hashed


def test_same_password_hashes_differently():
    # Each hash has its own random salt.
    assert security.hash_password("secret") != security.hash_password("secret")


def test_verify_password_accepts_the_right_password():
    hashed = security.hash_password("secret")
    assert security.verify_password("secret", hashed) is True


def test_verify_password_rejects_the_wrong_password():
    hashed = security.hash_password("secret")
    assert security.verify_password("wrong", hashed) is False


def test_verify_password_with_no_hash_is_false_but_still_does_the_work(mocker):
    # Unknown user, or a user with no password set. The dummy verification must
    # still run, so response timing doesn't reveal which usernames exist.
    # A spy wraps the real function and records how it was called.
    spy = mocker.spy(security.password_hash, "verify")
    assert security.verify_password("anything", None) is False
    spy.assert_called_once()


# --- Access tokens ---------------------------------------------------------


def test_access_token_round_trip():
    token = security.create_access_token(42)
    assert security.decode_access_token(token) == 42


def test_access_token_claims():
    payload = jwt.decode(
        security.create_access_token(42), JWT_SECRET, algorithms=[JWT_ALGORITHM]
    )
    assert payload["sub"] == "42"  # a string, as PyJWT requires
    assert payload["exp"] == payload["iat"] + ACCESS_TOKEN_EXPIRY_MINUTES * 60


def test_expired_token_is_rejected():
    token = _encode({"sub": "1", "exp": _in(-1)})
    with pytest.raises(jwt.ExpiredSignatureError):
        security.decode_access_token(token)


def test_tampered_token_is_rejected():
    token = security.create_access_token(42)
    # Flip the first character of the signature, so the change is certain.
    head, signature = token.rsplit(".", 1)
    flipped = ("A" if signature[0] != "A" else "B") + signature[1:]
    with pytest.raises(jwt.InvalidSignatureError):
        security.decode_access_token(f"{head}.{flipped}")


def test_token_signed_with_another_key_is_rejected():
    token = _encode({"sub": "1", "exp": _in(5)}, key="another-key-" * 5)
    with pytest.raises(jwt.InvalidSignatureError):
        security.decode_access_token(token)


def test_token_with_another_algorithm_is_rejected():
    # Even with the right secret, only the configured algorithm is accepted.
    other = "HS512" if JWT_ALGORITHM != "HS512" else "HS256"
    token = _encode({"sub": "1", "exp": _in(5)}, algorithm=other)
    with pytest.raises(jwt.InvalidAlgorithmError):
        security.decode_access_token(token)


# One test per payload. `id` is the name shown in the results.
@pytest.mark.parametrize(
    "payload",
    [
        pytest.param({"sub": "1"}, id="no-exp"),
        pytest.param({"exp": _in(5)}, id="no-sub"),
    ],
)
def test_token_missing_a_required_claim_is_rejected(payload):
    with pytest.raises(jwt.MissingRequiredClaimError):
        security.decode_access_token(_encode(payload))


def test_token_with_a_non_numeric_subject_is_rejected():
    token = _encode({"sub": "not-a-number", "exp": _in(5)})
    with pytest.raises(jwt.InvalidTokenError):
        security.decode_access_token(token)


def test_garbage_is_rejected():
    with pytest.raises(jwt.InvalidTokenError):
        security.decode_access_token("not-a-token")


# --- Refresh tokens --------------------------------------------------------


def test_refresh_token_hash_matches_its_token():
    issued = security.create_refresh_token()
    assert issued.token_hash == security.hash_refresh_token(issued.token)
    assert issued.token_hash != issued.token  # never store the raw token


def test_refresh_token_hash_is_a_sha256_hex_digest():
    digest = security.hash_refresh_token("anything")
    assert len(digest) == 64
    assert int(digest, 16) >= 0  # raises ValueError if not hex
    assert security.hash_refresh_token("anything") == digest  # deterministic


def test_refresh_tokens_are_unique():
    first = security.create_refresh_token()
    second = security.create_refresh_token()
    assert first.token != second.token
    assert first.token_hash != second.token_hash


def test_refresh_token_expires_after_the_configured_number_of_days():
    lifetime = timedelta(days=REFRESH_TOKEN_EXPIRY_DAYS)

    before = datetime.now(UTC)
    expires_at = security.create_refresh_token().expires_at
    after = datetime.now(UTC)

    assert expires_at.tzinfo is not None  # timezone-aware
    assert before + lifetime <= expires_at <= after + lifetime
