"""Contains project configuration."""

import os

from dotenv import load_dotenv
from sqlalchemy.engine import URL

load_dotenv()

for name in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DBNAME"):
    if not os.getenv(name):
        raise RuntimeError(f"{name} is not set")

POSTGRES_USER = os.getenv("POSTGRES_USER")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD")
POSTGRES_HOST = os.getenv("POSTGRES_HOST", "localhost")
POSTGRES_PORT = int(os.getenv("POSTGRES_PORT", "5432"))
POSTGRES_DBNAME = os.getenv("POSTGRES_DBNAME")
POSTGRES_SCHEMA = os.getenv("POSTGRES_SCHEMA", "public")

POSTGRES_SERVER_URL = URL.create(
    drivername="postgresql+psycopg",
    username=POSTGRES_USER,
    password=POSTGRES_PASSWORD,
    host=POSTGRES_HOST,
    port=POSTGRES_PORT,
    database="postgres",
)

POSTGRES_DATABASE_URL = POSTGRES_SERVER_URL.set(database=POSTGRES_DBNAME)
POSTGRES_SCHEMA_URL = POSTGRES_DATABASE_URL.update_query_pairs(
    [("options", f"-csearch_path={POSTGRES_SCHEMA}")]
)
