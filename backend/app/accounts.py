"""Account operations: create a user, reset a password, revoke refresh tokens.

The administrator commands (app/admin.py) and the API use these. `create_user`,
`reset_password` and `issue_tokens` commit their own changes. `revoke_refresh_tokens` does not: its
caller commits, so it can be part of a larger change.
"""

import hashlib
import re
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from app import security
from app.config import ONE_TIME_CODE_EXPIRY_SECONDS
from app.models.oauth_identity import OAuthIdentity
from app.models.one_time_code import OneTimeCode
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.schemas.auth import LoginResponse

# A temporary password is read out or written down for the user, so it avoids
# look-alike characters (0 and O, 1 and l and I).
_PASSWORD_ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_PASSWORD_LENGTH = 12

# The name under which Google is stored in `oauth_identities.provider`.
GOOGLE = "google"

# An LRN is exactly 12 digits. `[0-9]` and not `\d`, which also accepts the digits
# of other scripts.
_LRN_PATTERN = re.compile(r"[0-9]{12}")


class AccountError(Exception):
    """An operation was refused. The message is written for the administrator."""


class GoogleAccountInUse(AccountError):
    """That Google account is already linked to a user."""


class GoogleAlreadyLinked(AccountError):
    """The user already has a Google account linked."""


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

    Also removes their Google link. Someone who knew the old password may have
    linked their own Google account, and could otherwise keep signing in with it.

    The administrator never learns the password the user chooses afterwards.
    """
    user = session.exec(select(User).where(User.username == username)).first()
    if user is None:
        raise AccountError(f"There is no user named {username!r}.")

    temporary_password = generate_temporary_password()
    user.password_hash = security.hash_password(temporary_password)
    user.must_change_password = True
    identity = get_google_identity(session, user.id)
    if identity is not None:
        session.delete(identity)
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


def issue_tokens(session: Session, user: User) -> LoginResponse:
    """Start a session for a user who has just proved who they are."""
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


def get_google_identity(session: Session, user_id: int) -> OAuthIdentity | None:
    """The Google account linked to a user, or None."""
    return session.exec(
        select(OAuthIdentity).where(
            OAuthIdentity.user_id == user_id, OAuthIdentity.provider == GOOGLE
        )
    ).first()


def find_user_by_google(session: Session, subject: str) -> User | None:
    """The user a Google account is linked to, or None."""
    return session.exec(
        select(User)
        .join(OAuthIdentity)
        .where(OAuthIdentity.provider == GOOGLE, OAuthIdentity.subject == subject)
    ).first()


def link_google(
    session: Session, user_id: int, subject: str, email: str | None
) -> None:
    """Link a Google account to a user. `subject` is Google's id for the account."""
    if find_user_by_google(session, subject) is not None:
        raise GoogleAccountInUse("That Google account is already linked to a user.")
    if get_google_identity(session, user_id) is not None:
        raise GoogleAlreadyLinked("This user already has a Google account linked.")

    session.add(
        OAuthIdentity(
            user_id=user_id,
            provider=GOOGLE,
            subject=subject,
            email=email,
            linked_at=datetime.now(UTC),
        )
    )
    try:
        session.commit()
    except IntegrityError:
        # Two requests linked the same account at the same moment.
        session.rollback()
        raise AccountError("The Google account could not be linked.")


def unlink_google(session: Session, user_id: int) -> bool:
    """Remove a user's Google link and sign them out everywhere.

    Returns False, and changes nothing, if no Google account was linked.
    """
    identity = get_google_identity(session, user_id)
    if identity is None:
        return False
    session.delete(identity)
    revoke_refresh_tokens(session, user_id)
    session.commit()
    return True


def _hash_code(raw_code: str) -> str:
    # SHA-256, as for refresh tokens: the code is long and random.
    return hashlib.sha256(raw_code.encode()).hexdigest()


def create_one_time_code(session: Session, user_id: int, purpose: str) -> str:
    """Create a short-lived code that works once, for one purpose. Returns it."""
    raw_code = secrets.token_urlsafe(32)
    session.add(
        OneTimeCode(
            code_hash=_hash_code(raw_code),
            purpose=purpose,
            user_id=user_id,
            expires_at=datetime.now(UTC)
            + timedelta(seconds=ONE_TIME_CODE_EXPIRY_SECONDS),
        )
    )
    session.commit()
    return raw_code


def consume_one_time_code(session: Session, raw_code: str, purpose: str) -> int | None:
    """Use up a code. Returns the user's id, or None if it cannot be used.

    A code that is unknown, expired, already used or meant for another purpose
    all give None. One UPDATE both checks and marks the code, so even two
    requests at the same moment cannot both succeed.
    """
    statement = (
        update(OneTimeCode)
        .where(
            col(OneTimeCode.code_hash) == _hash_code(raw_code),
            col(OneTimeCode.purpose) == purpose,
            col(OneTimeCode.used).is_(False),
            col(OneTimeCode.expires_at) > datetime.now(UTC),
        )
        .values(used=True)
        .returning(OneTimeCode.user_id)
    )
    user_id = session.exec(statement).scalar_one_or_none()
    session.commit()
    return user_id
