"""The only code that talks to Google, through Authlib. Tests replace it.

`start` sends the browser to Google, and `finish` reads the answer when Google
sends the browser back. Both need the session cookie: Authlib keeps its `state`,
`nonce` and PKCE values there between the two calls.
"""

from typing import NamedTuple

import httpx2
from authlib.common.errors import AuthlibBaseError
from authlib.integrations.starlette_client import OAuth
from joserfc.errors import JoseError
from starlette.requests import Request
from starlette.responses import RedirectResponse

from app import config

oauth = OAuth()
oauth.register(
    name="google",
    client_id=config.GOOGLE_CLIENT_ID,
    client_secret=config.GOOGLE_CLIENT_SECRET,
    # Google publishes its addresses and signing keys here. Authlib fetches them.
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    # openid gives the account's permanent id (`sub`), email gives the address.
    # S256 turns on PKCE.
    client_kwargs={"scope": "openid email", "code_challenge_method": "S256"},
)


class GoogleError(Exception):
    """Google could not be reached, or its answer could not be trusted."""


class Identity(NamedTuple):
    """Who Google says the user is."""

    sub: str
    email: str | None
    email_verified: bool


# Anything Authlib, its ID token checks or the network can raise.
_FAILURES = (AuthlibBaseError, JoseError, httpx2.HTTPError, ValueError)


# `async def` and `await` are needed because Authlib's Starlette client is async.
async def start(request: Request, redirect_uri: str) -> RedirectResponse:
    """A redirect that takes the browser to Google."""
    try:
        return await oauth.google.authorize_redirect(request, redirect_uri)
    except _FAILURES as error:
        raise GoogleError(str(error))


async def finish(request: Request) -> Identity:
    """Swap Google's authorization code for the user's verified identity."""
    try:
        # Also checks the state, and the ID token's signature, nonce and expiry.
        token = await oauth.google.authorize_access_token(request)
    except _FAILURES as error:
        raise GoogleError(str(error))

    claims = token.get("userinfo")
    if not claims or not claims.get("sub"):
        raise GoogleError("Google sent no identity")
    return Identity(
        sub=claims["sub"],
        email=claims.get("email"),
        email_verified=claims.get("email_verified") is True,
    )
