"""The FastAPI application."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app import security
from app.db import get_session
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.schemas.auth import (
    AccessTokenResponse,
    LoginResponse,
    RefreshRequest,
    RegisterRequest,
    UserPublic,
)

app = FastAPI()

SessionDep = Annotated[Session, Depends(get_session)]


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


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
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username already taken",
        )
    session.refresh(user)
    return user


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
    stored = session.exec(
        select(RefreshToken).where(
            RefreshToken.token_hash == security.hash_refresh_token(body.refresh_token)
        )
    ).first()

    # One message for any failure, so it doesn't reveal which check failed.
    if stored is None or stored.revoked or stored.expires_at <= datetime.now(UTC):
        raise _unauthorized("Invalid refresh token")

    user = session.get(User, stored.user_id)
    if user is None or not user.is_active:
        raise _unauthorized("Invalid refresh token")

    return AccessTokenResponse(access_token=security.create_access_token(user.id))
