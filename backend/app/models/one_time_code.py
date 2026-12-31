"""One-time codes, used while logging in with Google or linking a Google account."""

from datetime import datetime

from sqlalchemy import Column, DateTime
from sqlmodel import Field, SQLModel


class OneTimeCode(SQLModel, table=True):
    __tablename__ = "one_time_codes"

    id: int | None = Field(default=None, primary_key=True)
    # SHA-256 hash of the code. The code itself is never stored.
    code_hash: str = Field(unique=True, index=True)
    # What the code may be used for: "link" or "login". A code works for its own
    # purpose only.
    purpose: str
    user_id: int = Field(foreign_key="users.id", index=True)
    expires_at: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False)
    )
    # Set to True when the code is used. A code works once.
    used: bool = False
