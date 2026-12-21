"""Database engine and the session dependency."""

from collections.abc import Iterator

from sqlmodel import Session, create_engine

from app.config import POSTGRES_SCHEMA_URL

engine = create_engine(POSTGRES_SCHEMA_URL)


def get_session() -> Iterator[Session]:
    """Give each request its own session, closed when the request ends."""
    with Session(engine) as session:
        yield session
