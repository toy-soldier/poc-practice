"""The endpoints for linking a Google account and signing in with it.

`/link` and `/login` are visited by the browser itself, and `/callback` is where
Google sends it back. Those three always answer with a redirect, and report
problems to the frontend as a short code in the URL. The others are ordinary
calls made by the frontend's server.
"""

import logging
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse
from sqlmodel import Session

from app import accounts, config, google
from app.dependencies import CurrentUserDep, SessionDep, unauthorized
from app.models.user import User
from app.schemas.auth import LoginResponse
from app.schemas.google import (
    GoogleConfigResponse,
    GoogleExchangeRequest,
    GoogleLinkResponse,
    GoogleStatusResponse,
)

logger = logging.getLogger(__name__)

# The purposes of our one-time codes.
LINK = "link"
LOGIN = "login"


def require_google() -> None:
    """Answer 404 when Google sign-in is not configured."""
    if not config.GOOGLE_LOGIN_ENABLED:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")


# Everything on this router answers 404 when Google sign-in is off.
router = APIRouter(prefix="/auth/google", dependencies=[Depends(require_google)])
# Except /config: the frontend asks it before it knows whether Google is on.
public_router = APIRouter(prefix="/auth/google")


def _to_frontend(**params: str) -> RedirectResponse:
    """Send the browser back to the frontend, with a result in the URL."""
    return RedirectResponse(
        f"{config.PUBLIC_FRONTEND_URL}/?{urlencode(params)}", status_code=302
    )


async def _to_google(request: Request) -> RedirectResponse:
    try:
        return await google.start(
            request, f"{config.PUBLIC_API_URL}/auth/google/callback"
        )
    except google.GoogleError:
        logger.warning("Could not start a Google sign-in", exc_info=True)
        return _to_frontend(google_error="google_failed")


def _may_link(user: User | None) -> bool:
    return user is not None and user.is_active and not user.must_change_password


@public_router.get("/config", response_model=GoogleConfigResponse)
def google_config() -> GoogleConfigResponse:
    """Whether to offer Google sign-in at all."""
    return GoogleConfigResponse(enabled=config.GOOGLE_LOGIN_ENABLED)


@router.post("/link-ticket", response_model=GoogleLinkResponse)
def link_ticket(user: CurrentUserDep, session: SessionDep) -> GoogleLinkResponse:
    """A one-time ticket that stands in for the access token in a browser URL."""
    return GoogleLinkResponse(
        ticket=accounts.create_one_time_code(session, user.id, LINK)
    )


@router.get("/link")
async def link(ticket: str, request: Request, session: SessionDep) -> RedirectResponse:
    """Start linking: check the ticket, remember the user, go to Google."""
    # `run_in_threadpool` runs ordinary (blocking) database code on another
    # thread, so that an `async def` endpoint does not hold up other requests.
    user_id = await run_in_threadpool(
        accounts.consume_one_time_code, session, ticket, LINK
    )
    if user_id is None:
        return _to_frontend(google_error="bad_ticket")

    # `request.session` is the signed cookie. The browser can read it but cannot
    # change it.
    request.session.clear()
    request.session["mode"] = LINK
    request.session["user_id"] = user_id
    return await _to_google(request)


@router.get("/login")
async def login(request: Request) -> RedirectResponse:
    """Start a Google sign-in."""
    request.session.clear()
    request.session["mode"] = LOGIN
    return await _to_google(request)


def _finish_link(
    session: Session, user_id: int, identity: google.Identity
) -> RedirectResponse:
    # Checked again: the account may have changed while the user was at Google.
    if not _may_link(session.get(User, user_id)):
        return _to_frontend(google_error="link_failed")
    # The address is only displayed, and only kept if Google has verified it.
    email = identity.email if identity.email_verified else None
    try:
        accounts.link_google(session, user_id, identity.sub, email)
    except accounts.GoogleAccountInUse:
        return _to_frontend(google_error="account_in_use")
    except accounts.GoogleAlreadyLinked:
        return _to_frontend(google_error="already_linked")
    except accounts.AccountError:
        return _to_frontend(google_error="link_failed")
    return _to_frontend(google_result="linked")


def _finish_login(session: Session, identity: google.Identity) -> RedirectResponse:
    # Only the permanent id is matched, never the email. No account is created.
    user = accounts.find_user_by_google(session, identity.sub)
    # One answer for "not linked" and "disabled", so it reveals nothing.
    if user is None or not user.is_active:
        return _to_frontend(google_error="not_linked")
    code = accounts.create_one_time_code(session, user.id, LOGIN)
    return _to_frontend(google_code=code)


@router.get("/callback")
async def callback(request: Request, session: SessionDep) -> RedirectResponse:
    """Where Google sends the browser back, for both linking and signing in."""
    # `pop` reads and removes, so the callback works once per start.
    mode = request.session.pop("mode", None)
    user_id = request.session.pop("user_id", None)
    if mode not in (LINK, LOGIN):
        return _to_frontend(google_error="google_failed")

    try:
        identity = await google.finish(request)
    except google.GoogleError:
        logger.warning("A Google sign-in failed", exc_info=True)
        return _to_frontend(google_error="google_failed")
    finally:
        request.session.clear()

    if mode == LINK:
        return await run_in_threadpool(_finish_link, session, user_id, identity)
    return await run_in_threadpool(_finish_login, session, identity)


@router.post("/exchange", response_model=LoginResponse)
def exchange(body: GoogleExchangeRequest, session: SessionDep) -> LoginResponse:
    """Swap a login code for tokens. The answer is the same as for /auth/login."""
    user_id = accounts.consume_one_time_code(session, body.code, LOGIN)
    user = session.get(User, user_id) if user_id is not None else None
    if user is None or not user.is_active:
        raise unauthorized("Invalid or expired code")
    return accounts.issue_tokens(session, user)


@router.get("", response_model=GoogleStatusResponse)
def google_status(user: CurrentUserDep, session: SessionDep) -> GoogleStatusResponse:
    """Whether the logged-in user has linked a Google account."""
    identity = accounts.get_google_identity(session, user.id)
    return GoogleStatusResponse(
        linked=identity is not None, email=identity.email if identity else None
    )


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def unlink(user: CurrentUserDep, session: SessionDep) -> None:
    """Remove the Google link. This also ends every session of the user."""
    accounts.unlink_google(session, user.id)
