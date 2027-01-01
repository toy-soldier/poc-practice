"""Request and response shapes for the Google endpoints."""

from sqlmodel import SQLModel


class GoogleConfigResponse(SQLModel):
    enabled: bool


class GoogleLinkResponse(SQLModel):
    ticket: str


class GoogleExchangeRequest(SQLModel):
    code: str


class GoogleStatusResponse(SQLModel):
    linked: bool
    email: str | None = None
