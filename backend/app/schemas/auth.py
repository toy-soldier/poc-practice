"""Request and response shapes for the auth endpoints."""

from sqlmodel import Field, SQLModel

from app.models.user import UserBase


class RegisterRequest(SQLModel):
    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=8, max_length=128)


class UserPublic(UserBase):
    id: int


class RefreshRequest(SQLModel):
    refresh_token: str


class AccessTokenResponse(SQLModel):
    access_token: str
    token_type: str = "bearer"


class LoginResponse(AccessTokenResponse):
    refresh_token: str
    must_change_password: bool


class ChangePasswordRequest(SQLModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


class MessageResponse(SQLModel):
    message: str
