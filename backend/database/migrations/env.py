"""Alembic script to run migrations."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool
from sqlmodel import SQLModel

import app.models  # noqa: F401  (this must import every model module)
from app.config import POSTGRES_SCHEMA_URL

# Alembic's own settings, read from alembic.ini.
config = context.config

# Set up logging as described in alembic.ini.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# The description of all our tables (registered by importing app.models above).
# `alembic revision --autogenerate` compares it with the real database to write
# a migration, and `alembic check` uses it to detect drift.
target_metadata = SQLModel.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    # "Offline" mode writes the SQL out instead of running it (`--sql`).
    # `literal_binds` puts the values into the SQL text.
    context.configure(
        url=POSTGRES_SCHEMA_URL.render_as_string(hide_password=False),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    # NullPool: no connection pool. This is a short command that opens one
    # connection and exits.
    engine = create_engine(POSTGRES_SCHEMA_URL, poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


# Alembic runs this file and decides the mode: online, unless started with --sql.
if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
