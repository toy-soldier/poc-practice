"""The FastAPI application."""

from datetime import UTC, datetime
from typing import Annotated

import jwt
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app import security
from app.db import get_session
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.schemas.auth import (
    AccessTokenResponse,
    ChangePasswordRequest,
    LoginResponse,
    MessageResponse,
    RefreshRequest,
    RegisterRequest,
    UserPublic,
)

# The application object. Each `@app.post(...)` or `@app.get(...)` below ties a
# function to a URL.
app = FastAPI()

# `Annotated[Session, Depends(get_session)]` reads as: "a Session, which FastAPI
# creates by calling get_session". A function that lists a `SessionDep` parameter
# gets one session, shared by everything that handles the same request.
SessionDep = Annotated[Session, Depends(get_session)]

# Reads the "Authorization: Bearer <token>" header.
# The URL tells the interactive docs page where to log in.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login")


# A leading underscore marks a helper meant for use only in this file.
# The WWW-Authenticate header is required by the HTTP standard on a 401 answer.
def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _find_refresh_token(session: Session, raw_token: str) -> RefreshToken | None:
    """Look up a refresh token row. Only the hash of the token is stored."""
    # `.first()` gives the first matching row, or None when there is none.
    return session.exec(
        select(RefreshToken).where(
            RefreshToken.token_hash == security.hash_refresh_token(raw_token)
        )
    ).first()


def get_authenticated_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    session: SessionDep,
) -> User:
    """Return the user behind the access token, or answer 401.

    Use this where any user (including those who must change their password)
    is allowed.  Everything else should use `get_current_user`.
    """
    try:
        user_id = security.decode_access_token(token)
    except jwt.InvalidTokenError:
        raise _unauthorized("Invalid or expired token")

    # Loading the user means an account that was disabled stops working
    # immediately, without waiting for its access token to expire.
    user = session.get(User, user_id)
    if user is None or not user.is_active:
        raise _unauthorized("Invalid or expired token")
    return user


def get_current_user(
    user: Annotated[User, Depends(get_authenticated_user)],
) -> User:
    """Like `get_authenticated_user`, but refuses users who must change their password."""
    if user.must_change_password:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Password change required",
        )
    return user


# Shorthand names, like SessionDep. A function that lists a `CurrentUserDep`
# parameter receives the logged-in user. If there is none, FastAPI answers 401
# (or 403) and the function never runs.
AuthenticatedUserDep = Annotated[User, Depends(get_authenticated_user)]
CurrentUserDep = Annotated[User, Depends(get_current_user)]


# `response_model` cuts whatever the function returns down to those fields, so the
# password hash can never be sent. `body` is the JSON the client sent, checked
# against RegisterRequest.
@app.post(
    "/auth/register",
    status_code=status.HTTP_201_CREATED,
    response_model=UserPublic,
)
def register(body: RegisterRequest, session: SessionDep) -> User:
    """Create an account. The username's unique index prevents duplicates."""
    user = User(
        username=body.username,
        password_hash=security.hash_password(body.password),
        must_change_password=False,  # they chose their own password
    )
    session.add(user)
    # The unique index on username rejects a duplicate when we save.
    try:
        session.commit()
    except IntegrityError:
        # Undo the failed save, then answer with a clear 409.
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username already taken",
        )
    # Reload the row so `id`, assigned by the database, is filled in.
    session.refresh(user)
    return user


# `form` is the standard login form: fields `username` and `password`, sent as
# form data and not as JSON.
@app.post("/auth/login", response_model=LoginResponse)
def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    session: SessionDep,
) -> LoginResponse:
    """Check the credentials, then issue an access token and a refresh token."""
    user = session.exec(select(User).where(User.username == form.username)).first()

    # Always verify, even for an unknown user, so timing doesn't reveal usernames.
    password_ok = security.verify_password(
        form.password, user.password_hash if user else None
    )
    if user is None or not password_ok or not user.is_active:
        raise _unauthorized("Incorrect username or password")

    issued = security.create_refresh_token()
    session.add(
        RefreshToken(
            user_id=user.id,
            token_hash=issued.token_hash,  # the raw token is never stored
            expires_at=issued.expires_at,
        )
    )

    # Take what we need from `user` before committing: a commit marks loaded
    # objects as stale, so reading them afterwards would query the database again.
    access_token = security.create_access_token(user.id)
    must_change_password = user.must_change_password
    session.commit()

    return LoginResponse(
        access_token=access_token,
        refresh_token=issued.token,
        must_change_password=must_change_password,
    )


@app.post("/auth/refresh", response_model=AccessTokenResponse)
def refresh(body: RefreshRequest, session: SessionDep) -> AccessTokenResponse:
    """Exchange a valid refresh token for a new access token."""
    stored = _find_refresh_token(session, body.refresh_token)

    # One message for any failure, so it doesn't reveal which check failed.
    if stored is None or stored.revoked or stored.expires_at <= datetime.now(UTC):
        raise _unauthorized("Invalid refresh token")

    user = session.get(User, stored.user_id)
    if user is None or not user.is_active:
        raise _unauthorized("Invalid refresh token")

    return AccessTokenResponse(access_token=security.create_access_token(user.id))


# 204 means "success, no body". The function returns None.
@app.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(body: RefreshRequest, session: SessionDep) -> None:
    """Revoke the refresh token. Always answers 204, so it reveals nothing.

    The access token is not involved: it may already have expired,
    and it stays valid until it does.
    The refresh token indicates who to logout.
    """
    stored = _find_refresh_token(session, body.refresh_token)
    if stored is not None and not stored.revoked:
        stored.revoked = True
        session.commit()


@app.get("/me", response_model=UserPublic)
def read_me(current_user: CurrentUserDep) -> User:
    """The logged-in user."""
    return current_user


@app.post("/auth/change-password", response_model=MessageResponse)
def change_password(
    body: ChangePasswordRequest,
    user: AuthenticatedUserDep,
    session: SessionDep,
) -> MessageResponse:
    """Change the password, and sign the user out of every device.

    This is the one endpoint that a user who must change their password
    can still call. The current password is required even though the user is
    logged in, so a stolen access token alone can't lock the owner out.
    """
    if not security.verify_password(body.current_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )
    if body.new_password == body.current_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be different from the current one",
        )

    # Change the user's row. Nothing is saved until the commit below. `user` was
    # loaded through this same session, so the commit saves it.
    user.password_hash = security.hash_password(body.new_password)
    user.must_change_password = False
    # Revoke every refresh token of this user, on every device.
    for stored in session.exec(
        select(RefreshToken).where(RefreshToken.user_id == user.id)
    ).all():
        stored.revoked = True
    session.commit()
    return MessageResponse(message="Password changed. Please log in again.")
