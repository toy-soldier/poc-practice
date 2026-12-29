"""User models."""

from sqlalchemy import CheckConstraint
from sqlmodel import Field, SQLModel


class UserBase(SQLModel):
    """Fields that are safe to show to clients."""

    # unique: no two users share a name (the database enforces it).
    # index: makes looking a user up by name fast.
    username: str = Field(unique=True, index=True)
    # The learner's 12-digit LRN (Learner Reference Number). Staff have none. Any
    # number of users may have None, but no two share an LRN.
    lrn: str | None = Field(default=None, unique=True, index=True)
    # True means the user must choose a new password before doing anything else.
    # New accounts start as True: an administrator gives them a temporary password.
    must_change_password: bool = True


# `table=True` makes this class a database table. Without it, a SQLModel class
# is only a data shape (see UserBase above).
class User(UserBase, table=True):
    __tablename__ = "users"
    # The database itself refuses an LRN that is not exactly 12 digits, even if a
    # row is written by something other than this application.
    __table_args__ = (
        CheckConstraint("lrn ~ '^[0-9]{12}$'", name="ck_users_lrn_format"),
    )

    # None until the row is saved: the database assigns the id.
    id: int | None = Field(default=None, primary_key=True)
    # None means no password is set (for example, a later login through Google).
    password_hash: str | None = None
    # A disabled account (False) can no longer log in or use its tokens.
    is_active: bool = True
