"""Pytest setup: a real Postgres test database, built by the migrations.

The test database name must be set in the environment BEFORE `app.config`
is imported, because config reads it at import time. That is why the `app`
and `database` imports sit below the environment block instead of at the top.
"""

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from dotenv import load_dotenv
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlmodel import Session, SQLModel

# This file is backend/tests/conftest.py, so parents[0] is tests/ and parents[1]
# is backend/.
BACKEND = Path(__file__).resolve().parents[1]

# --- Point the whole app at the test database (before any app import) ---
load_dotenv()
_name = os.environ.get("POSTGRES_DBNAME")
if not _name:
    raise RuntimeError("POSTGRES_DBNAME is not set")
if not _name.endswith("_test"):
    os.environ["POSTGRES_DBNAME"] = f"{_name}_test"

# These imports must stay below the block above.
# `noqa: F401` silences the style checker's "imported but unused" warning for
# `models`: it is imported only so that all the tables get registered.
from app import config, models  # noqa: F401
from app.main import app
from database import setup


def _drop_test_database() -> None:
    """Drop the test database. Refuses any name not ending in '_test'."""
    name = config.POSTGRES_DBNAME
    assert name.endswith("_test"), f"refusing to drop non-test database {name!r}"

    server_engine = create_engine(
        config.POSTGRES_SERVER_URL, isolation_level="AUTOCOMMIT"
    )
    try:
        with server_engine.connect() as conn:
            quoted = server_engine.dialect.identifier_preparer.quote(name)
            # WITH (FORCE) needs Postgres 13+; kicks out leftover connections.
            conn.execute(text(f"DROP DATABASE IF EXISTS {quoted} WITH (FORCE)"))
    finally:
        server_engine.dispose()


# A fixture is a setup helper: pytest passes it to any test that names it as a
# parameter. `scope="session"` builds it once for the whole run, and the code
# after `yield` runs when the run is over.
@pytest.fixture(scope="session")
def engine():
    """Fresh test database, schema built with `alembic upgrade head`."""
    _drop_test_database()
    setup.ensure_database()
    setup.ensure_schema()

    assert (BACKEND / "alembic.ini").exists()
    command.upgrade(Config(str(BACKEND / "alembic.ini")), "head")

    eng = create_engine(config.POSTGRES_SCHEMA_URL)
    yield eng
    eng.dispose()


# Built again for every test. Asking for `engine` makes pytest build the test
# database first.
@pytest.fixture
def db_session(engine):
    """A plain session. Every table is emptied after each test."""
    with Session(engine) as session:
        yield session

    # The session is closed here, so TRUNCATE can't be blocked by its locks.
    # alembic_version is not in SQLModel.metadata, so it is left alone.
    tables = ", ".join(f'"{t.name}"' for t in SQLModel.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture
def client(db_session):
    """A test client for the FastAPI application."""
    # Depends on db_session so every table is emptied after each test.
    # TestClient calls the application directly, with no real network.
    with TestClient(app) as test_client:
        yield test_client
