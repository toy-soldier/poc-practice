"""Account operations: create a user, reset a password, revoke refresh tokens.

The administrator commands (app/admin.py) use these. `create_user` and
`reset_password` commit their own changes. `revoke_refresh_tokens` does not: its
caller commits, so it can be part of a larger change.
"""

import re
import secrets

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app import security
from app.models.refresh_token import RefreshToken
from app.models.user import User

# A temporary password is read out or written down for the user, so it avoids
# look-alike characters (0 and O, 1 and l and I).
_PASSWORD_ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_PASSWORD_LENGTH = 12

# An LRN is exactly 12 digits. `[0-9]` and not `\d`, which also accepts the digits
# of other scripts.
_LRN_PATTERN = re.compile(r"[0-9]{12}")


class AccountError(Exception):
    """An operation was refused. The message is written for the administrator."""


def generate_temporary_password() -> str:
    """A random password, about 69 bits strong, without look-alike characters."""
    return "".join(secrets.choice(_PASSWORD_ALPHABET) for _ in range(_PASSWORD_LENGTH))


def revoke_refresh_tokens(session: Session, user_id: int) -> None:
    """Revoke every refresh token of a user. The caller commits."""
    for stored in session.exec(
        select(RefreshToken).where(RefreshToken.user_id == user_id)
    ).all():
        stored.revoked = True


def create_user(session: Session, username: str, lrn: str | None = None) -> str:
    """Create an account with a temporary password, and return that password.

    The user has to choose a new password at the first login.
    """
    if not 3 <= len(username) <= 50 or username != username.strip():
        raise AccountError(
            "The username must be 3 to 50 characters, "
            "with no spaces at the start or the end."
        )
    # `fullmatch` needs the whole text to match.
    if lrn is not None and not _LRN_PATTERN.fullmatch(lrn):
        raise AccountError("The LRN must be exactly 12 digits.")
    if session.exec(select(User).where(User.username == username)).first():
        raise AccountError(f"The username {username!r} is already taken.")
    if lrn is not None and session.exec(select(User).where(User.lrn == lrn)).first():
        raise AccountError("That LRN already belongs to another user.")

    temporary_password = generate_temporary_password()
    session.add(
        User(
            username=username,
            lrn=lrn,
            password_hash=security.hash_password(temporary_password),
            must_change_password=True,
        )
    )
    try:
        session.commit()
    except IntegrityError:
        # Two administrators created the same user at the same moment.
        session.rollback()
        raise AccountError("The username or the LRN is already in use.")
    return temporary_password


def reset_password(session: Session, username: str) -> str:
    """Give a user a new temporary password, and sign them out everywhere.

    The administrator never learns the password the user chooses afterwards.
    """
    user = session.exec(select(User).where(User.username == username)).first()
    if user is None:
        raise AccountError(f"There is no user named {username!r}.")

    temporary_password = generate_temporary_password()
    user.password_hash = security.hash_password(temporary_password)
    user.must_change_password = True
    revoke_refresh_tokens(session, user.id)
    session.commit()
    return temporary_password


def find_refresh_token(session: Session, raw_token: str) -> RefreshToken | None:
    """Look up a refresh token row. Only the hash of the token is stored."""
    # `.first()` gives the first matching row, or None when there is none.
    return session.exec(
        select(RefreshToken).where(
            RefreshToken.token_hash == security.hash_refresh_token(raw_token)
        )
    ).first()
