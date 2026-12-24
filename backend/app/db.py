"""Database engine and the session dependency."""

from collections.abc import Iterator

from sqlmodel import Session, create_engine

from app.config import POSTGRES_SCHEMA_URL

# One engine for the whole application. It keeps a pool of database connections
# and only connects when it is first used.
engine = create_engine(POSTGRES_SCHEMA_URL)


def get_session() -> Iterator[Session]:
    """Give each request its own session, closed when the request ends."""
    # A function with `yield` runs in two parts: FastAPI runs the code before the
    # `yield` ahead of the endpoint, and the rest once the response is done.
    # The `with` closes the session in either case.
    with Session(engine) as session:
        yield session
