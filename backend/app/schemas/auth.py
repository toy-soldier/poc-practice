"""Request and response shapes for the auth endpoints."""

from sqlmodel import Field, SQLModel

from app.models.user import UserBase


# These are plain data shapes (no `table=True`, so no database tables). FastAPI
# uses them to check what comes in and to shape what goes out. A request that
# does not fit gets a 422 answer before our code runs.
class RegisterRequest(SQLModel):
    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=8, max_length=128)


# Everything in UserBase, plus the id. The password hash is not in UserBase,
# so it can never be sent to a client through this shape.
class UserPublic(UserBase):
    id: int


class RefreshRequest(SQLModel):
    refresh_token: str


class AccessTokenResponse(SQLModel):
    access_token: str
    token_type: str = "bearer"


# The same fields as AccessTokenResponse, plus these two.
class LoginResponse(AccessTokenResponse):
    refresh_token: str
    must_change_password: bool


class ChangePasswordRequest(SQLModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


class MessageResponse(SQLModel):
    message: str
