"""The link between a user and an account at an outside login provider."""

from datetime import datetime

from sqlalchemy import Column, DateTime, UniqueConstraint
from sqlmodel import Field, SQLModel


class OAuthIdentity(SQLModel, table=True):
    __tablename__ = "oauth_identities"
    # A provider account belongs to one user, and a user has one account per
    # provider. The database enforces both. The second constraint also serves as
    # the index for looking up a user's identities.
    __table_args__ = (
        UniqueConstraint(
            "provider", "subject", name="uq_oauth_identities_provider_subject"
        ),
        UniqueConstraint(
            "user_id", "provider", name="uq_oauth_identities_user_provider"
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id")
    # The provider's name, for now always "google".
    provider: str
    # The provider's own, permanent id for the account (for Google, the `sub`
    # claim). Unlike an email address, it never changes and is never reused.
    subject: str
    # The email address when the account was linked. Only shown to the user.
    email: str | None = None
    linked_at: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False)
    )
