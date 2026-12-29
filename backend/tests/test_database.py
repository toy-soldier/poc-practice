"""This module contains tests for the backend's database."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text

from database import setup

BACKEND = Path(__file__).resolve().parents[1]


# Naming `engine` as a parameter makes pytest build the test database first.
def test_models_match_migrations(engine):
    # Raises if the models differ from the migrations.
    command.check(Config(str(BACKEND / "alembic.ini")))


def test_setup_is_idempotent(engine):
    for _ in range(2):
        setup.ensure_database()
        setup.ensure_schema()


def test_session_works(db_session):
    assert db_session.execute(text("SELECT 1")).scalar() == 1


def test_migrations_have_a_single_head():
    # Two branches that each add a migration leave two "heads" after they are
    # merged, and `alembic upgrade head` then refuses to run.
    config = Config(str(BACKEND / "alembic.ini"))
    heads = ScriptDirectory.from_config(config).get_heads()
    assert len(heads) == 1, f"the migrations have several heads: {heads}"
