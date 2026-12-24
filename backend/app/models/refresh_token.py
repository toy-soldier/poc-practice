"""Refresh token model."""

from datetime import datetime

from sqlalchemy import Column, DateTime
from sqlmodel import Field, SQLModel


class RefreshToken(SQLModel, table=True):
    __tablename__ = "refresh_tokens"

    id: int | None = Field(default=None, primary_key=True)
    # Whose token this is. `foreign_key` ties it to a row of the users table.
    user_id: int = Field(foreign_key="users.id", index=True)
    # SHA-256 hash of the token. The token itself is never stored.
    token_hash: str = Field(unique=True, index=True)
    # Spelled out as a column so it is a timestamp WITH time zone. A plain
    # `datetime` field would be created without one.
    expires_at: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False)
    )
    # Set to True by logout or a password change. A revoked token stops working,
    # but its row is kept.
    revoked: bool = False
