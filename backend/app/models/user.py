"""User models."""

from sqlmodel import Field, SQLModel


class UserBase(SQLModel):
    """Fields that are safe to show to clients."""

    username: str = Field(unique=True, index=True)
    must_change_password: bool = True


class User(UserBase, table=True):
    __tablename__ = "users"

    id: int | None = Field(default=None, primary_key=True)
    password_hash: str | None = None
    is_active: bool = True
