"""Password hashing, access tokens (JWT) and refresh tokens."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import NamedTuple

import jwt
from fastapi.security import OAuth2PasswordBearer
from pwdlib import PasswordHash

from app.config import (
    ACCESS_TOKEN_EXPIRY_MINUTES,
    JWT_ALGORITHM,
    JWT_SECRET,
    REFRESH_TOKEN_EXPIRY_DAYS,
)

# Reads the "Authorization: Bearer <token>" header.
# The URL tells the interactive docs page where to log in.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login")

# Argon2id, with the library's recommended settings.
password_hash = PasswordHash.recommended()

# Hashed once at import. Verifying against it when no real hash exists
# keeps the response time of verify_password() similar,
# so timing doesn't reveal which usernames exist.
# (A name that starts with an underscore is meant for use only inside this file.)
_DUMMY_HASH = password_hash.hash("dummy-password-for-timing")


def hash_password(plain: str) -> str:
    """Hash a plaintext password."""
    return password_hash.hash(plain)


def verify_password(plain: str, hashed: str | None) -> bool:
    """Check a password. `hashed` is None for unknown users or no password set."""
    if hashed is None:
        password_hash.verify(plain, _DUMMY_HASH)
        return False
    return password_hash.verify(plain, hashed)


def create_access_token(user_id: int) -> str:
    """Create an access token for the client."""
    now = datetime.now(UTC)
    # Standard JWT fields: sub = whom the token is about, iat = issued at,
    # exp = expires at.
    payload = {
        "sub": str(user_id),  # PyJWT requires the subject to be a string
        "iat": now,
        "exp": now + timedelta(minutes=ACCESS_TOKEN_EXPIRY_MINUTES),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> int:
    """
    Decode the access token and return the encoded user id.
    Raises jwt.InvalidTokenError for any bad token
    (bad signature, expired, missing claims)
    """
    # Also raises an exception if the signature is wrong or the token has expired.
    # `require` rejects a token that lacks either field.
    payload = jwt.decode(
        token,
        JWT_SECRET,
        algorithms=[JWT_ALGORITHM],
        options={"require": ["exp", "sub"]},
    )
    # `sub` is text: turn it back into a number. If it is not one, the token is bad.
    try:
        return int(payload["sub"])
    except ValueError:
        raise jwt.InvalidTokenError("subject is not a user id")


# A NamedTuple is a small class with fixed, named fields: `issued.token`,
# `issued.token_hash` and `issued.expires_at`.
class IssuedRefreshToken(NamedTuple):
    """Represent a refresh token."""

    token: str
    token_hash: str
    expires_at: datetime


def create_refresh_token() -> IssuedRefreshToken:
    """Create a refresh token, its hash and its expiry."""
    # 32 random bytes, written as URL-safe text (43 characters).
    token = secrets.token_urlsafe(32)
    return IssuedRefreshToken(
        token=token,
        token_hash=hash_refresh_token(token),
        expires_at=datetime.now(UTC) + timedelta(days=REFRESH_TOKEN_EXPIRY_DAYS),
    )


def hash_refresh_token(token: str) -> str:
    """Hash the refresh token."""
    # SHA-256 is fine here: the token is long and random, unlike a password.
    return hashlib.sha256(token.encode()).hexdigest()
