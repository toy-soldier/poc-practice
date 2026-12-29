"""Defines the FastAPI app dependencies."""

from typing import Annotated

import jwt
from fastapi import Depends, HTTPException
from sqlmodel import Session
from starlette import status

from app import db, security
from app.models.user import User

# `Annotated[Session, Depends(get_session)]` reads as: "a Session, which FastAPI
# creates by calling get_session". A function that lists a `SessionDep` parameter
# gets one session, shared by everything that handles the same request.
SessionDep = Annotated[Session, Depends(db.get_session)]


# The WWW-Authenticate header is required by the HTTP standard on a 401 answer.
def unauthorized(detail: str) -> HTTPException:
    """Generate an 'Unauthorized' exception."""
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_authenticated_user(
    token: Annotated[str, Depends(security.oauth2_scheme)],
    session: SessionDep,
) -> User:
    """Return the user behind the access token, or answer 401.

    Use this where any user (including those who must change their password)
    is allowed.  Everything else should use `get_current_user`.
    """
    try:
        user_id = security.decode_access_token(token)
    except jwt.InvalidTokenError:
        raise unauthorized("Invalid or expired token")

    # Loading the user means an account that was disabled stops working
    # immediately, without waiting for its access token to expire.
    user = session.get(User, user_id)
    if user is None or not user.is_active:
        raise unauthorized("Invalid or expired token")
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
