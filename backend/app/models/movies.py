"""Movies model."""
from sqlmodel import Field, SQLModel


class Movies(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str
    genre: str
    sensitive: bool | None = False
