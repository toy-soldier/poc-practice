"""Tests for app/google.py: real Authlib, with no network.

Google's published addresses and keys are pre-loaded with our own, and the one
request to its token address is replaced. This does not prove that the real
Google behaves the same way. Only a manual sign-in does.
"""

import time
from urllib.parse import parse_qs, urlsplit

import pytest
from joserfc import jwt
from joserfc.jwk import RSAKey
from starlette.requests import Request

from app import google

KEY = RSAKey.generate_key(2048, parameters={"kid": "test-key"})
ISSUER = "https://accounts.google.com"
REDIRECT_URI = "http://localhost:8000/auth/google/callback"


@pytest.fixture
def client(monkeypatch):
    client = google.oauth.google
    monkeypatch.setattr(client, "client_id", "our-client-id")
    monkeypatch.setattr(client, "client_secret", "our-secret")
    monkeypatch.setattr(
        client,
        "server_metadata",
        {
            "_loaded_at": time.time(),  # tells Authlib not to fetch anything
            "issuer": ISSUER,
            "authorization_endpoint": f"{ISSUER}/authorize",
            "token_endpoint": f"{ISSUER}/token",
            "jwks": {"keys": [KEY.as_dict(private=False)]},
            "id_token_signing_alg_values_supported": ["RS256"],
        },
    )
    return client


def _request(session, query=""):
    return Request(
        {
            "type": "http",
            "method": "GET",
            "query_string": query.encode(),
            "headers": [],
            "session": session,
        }
    )


async def _round_trip(client, monkeypatch, **overrides):
    """Start a sign-in, then answer it with an ID token built from `overrides`."""
    session = {}
    response = await google.start(_request(session), REDIRECT_URI)
    sent = parse_qs(urlsplit(response.headers["location"]).query)
    assert sent["redirect_uri"] == [REDIRECT_URI]
    assert sent["scope"] == ["openid email"]
    assert sent["code_challenge_method"] == ["S256"]

    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "aud": "our-client-id",
        "sub": "google-sub",
        "email": "alice@example.com",
        "email_verified": True,
        "nonce": sent["nonce"][0],
        "iat": now,
        "exp": now + 300,
    } | overrides
    id_token = jwt.encode({"alg": "RS256", "kid": "test-key"}, claims, KEY)

    async def fetch_access_token(**kwargs):
        return {"id_token": id_token, "token_type": "Bearer"}

    monkeypatch.setattr(client, "fetch_access_token", fetch_access_token)
    state = overrides.get("state", sent["state"][0])
    return await google.finish(_request(session, f"code=abc&state={state}"))


# FastAPI installs `anyio`, which provides this marker for async tests.
@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_a_good_answer_gives_the_identity(client, monkeypatch):
    identity = await _round_trip(client, monkeypatch)
    assert identity == google.Identity("google-sub", "alice@example.com", True)


@pytest.mark.anyio
@pytest.mark.parametrize(
    "bad",
    [
        {"nonce": "someone-elses"},
        {"aud": "another-app"},
        {"iss": "https://evil.example"},
        {"exp": 1},
        {"state": "forged"},
    ],
    ids=["nonce", "audience", "issuer", "expired", "state"],
)
async def test_a_bad_answer_is_refused(client, monkeypatch, bad):
    with pytest.raises(google.GoogleError):
        await _round_trip(client, monkeypatch, **bad)
