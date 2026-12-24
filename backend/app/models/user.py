"""User models."""

from sqlmodel import Field, SQLModel


class UserBase(SQLModel):
    """Fields that are safe to show to clients."""

    # unique: no two users share a name (the database enforces it).
    # index: makes looking a user up by name fast.
    username: str = Field(unique=True, index=True)
    # True means the user must choose a new password before doing anything else.
    # New accounts start as True. `register` sets False, because those users
    # chose their own password.
    must_change_password: bool = True


# `table=True` makes this class a database table. Without it, a SQLModel class
# is only a data shape (see UserBase above).
class User(UserBase, table=True):
    __tablename__ = "users"

    # None until the row is saved: the database assigns the id.
    id: int | None = Field(default=None, primary_key=True)
    # None means no password is set (for example, a later login through Google).
    password_hash: str | None = None
    # A disabled account (False) can no longer log in or use its tokens.
    is_active: bool = True
