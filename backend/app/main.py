"""The FastAPI application."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlmodel import select

from app import accounts, security
from app.dependencies import (
    AuthenticatedUserDep,
    CurrentUserDep,
    SessionDep,
    unauthorized,
)
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.schemas.auth import (
    AccessTokenResponse,
    ChangePasswordRequest,
    LoginResponse,
    MessageResponse,
    RefreshRequest,
    UserPublic,
)

# The application object. Each `@app.post(...)` or `@app.get(...)` below ties a
# function to a URL.
app = FastAPI()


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
        raise unauthorized("Incorrect username or password")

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
    stored = accounts.find_refresh_token(session, body.refresh_token)

    # One message for any failure, so it doesn't reveal which check failed.
    if stored is None or stored.revoked or stored.expires_at <= datetime.now(UTC):
        raise unauthorized("Invalid refresh token")

    user = session.get(User, stored.user_id)
    if user is None or not user.is_active:
        raise unauthorized("Invalid refresh token")

    return AccessTokenResponse(access_token=security.create_access_token(user.id))


# 204 means "success, no body". The function returns None.
@app.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(body: RefreshRequest, session: SessionDep) -> None:
    """Revoke the refresh token. Always answers 204, so it reveals nothing.

    The access token is not involved: it may already have expired,
    and it stays valid until it does.
    The refresh token indicates who to logout.
    """
    stored = accounts.find_refresh_token(session, body.refresh_token)
    if stored is not None and not stored.revoked:
        stored.revoked = True
        session.commit()


# `response_model` cuts whatever the function returns down to those fields, so the
# password hash can never be sent.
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
    accounts.revoke_refresh_tokens(session, user.id)
    session.commit()
    return MessageResponse(message="Password changed. Please log in again.")
