"""Create the database and schema if they don't exist."""

import logging
from sqlalchemy import create_engine, text

from backend.app.config import (
    POSTGRES_DATABASE_URL,
    POSTGRES_DBNAME,
    POSTGRES_SCHEMA,
    POSTGRES_SERVER_URL,
)
import logging

# Configure logging once at the entry point
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)

logger = logging.getLogger(__name__)


def ensure_database() -> None:
    """Ensure that the database exists."""
    engine = create_engine(POSTGRES_SERVER_URL, isolation_level="AUTOCOMMIT")

    # since Postgres doesn't support a native CREATE DATABASE IF NOT EXISTS syntax,
    # we must query the pg_database system catalog first and execute the creation conditionally.
    try:
        with engine.connect() as conn:
            logger.info("Checking if database exists...")
            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": POSTGRES_DBNAME},
            ).scalar()
            if not exists:
                logger.info(f"Database {POSTGRES_DBNAME} does not exist, creating...")
                quoted = engine.dialect.identifier_preparer.quote(POSTGRES_DBNAME)
                conn.execute(text(f"CREATE DATABASE {quoted}"))
                logger.info(f"Database {POSTGRES_DBNAME} created.")
    finally:
        logger.info(f"Database {POSTGRES_DBNAME} is available for use!")
        engine.dispose()

def ensure_schema() -> None:
    """Ensure that the schema exists."""
    engine = create_engine(
        POSTGRES_DATABASE_URL
    )  # the database URL, not the schema URL
    try:
        with engine.begin() as conn:
            logger.info(f"Creating schema {POSTGRES_SCHEMA} if it doesn't exist...")
            quoted = engine.dialect.identifier_preparer.quote(POSTGRES_SCHEMA)
            conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {quoted}"))
    finally:
        logger.info(f"Schema {POSTGRES_SCHEMA} is available for use!")
        engine.dispose()


if __name__ == "__main__":
    ensure_database()
    ensure_schema()
