"""Contains project configuration."""

import logging
import os

from dotenv import load_dotenv
from sqlalchemy.engine import URL

# Copy the settings from the .env file into the environment.
# These values are read once, when this file is first imported.
load_dotenv()

# Refuse to start if a required setting is missing or empty.
for name in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DBNAME", "JWT_SECRET"):
    if not os.getenv(name):
        raise RuntimeError(f"{name} is not set")

# The second argument of os.getenv() is the default, used when a setting is absent.
# Environment variables are always text, so numbers are converted with int().
POSTGRES_USER = os.getenv("POSTGRES_USER")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD")
POSTGRES_HOST = os.getenv("POSTGRES_HOST", "localhost")
POSTGRES_PORT = int(os.getenv("POSTGRES_PORT", "5432"))
POSTGRES_DBNAME = os.getenv("POSTGRES_DBNAME")
POSTGRES_SCHEMA = os.getenv("POSTGRES_SCHEMA", "public")

# Three URLs for the same Postgres server:
#   SERVER   the built-in "postgres" database, used to create or drop databases
#   DATABASE this application's own database
#   SCHEMA   the same, and sets the default schema for the connection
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

JWT_SECRET = os.getenv("JWT_SECRET")
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
ACCESS_TOKEN_EXPIRY_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRY_MINUTES", "15"))
REFRESH_TOKEN_EXPIRY_DAYS = int(os.getenv("REFRESH_TOKEN_EXPIRY_DAYS", "7"))

# Login with Google is optional. It is on only when both Google settings are set,
# and setting just one of them is a mistake, so the application refuses to start.
# a variable with a value of None or "" is Falsy
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET")
GOOGLE_LOGIN_ENABLED = bool(GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET)
if bool(GOOGLE_CLIENT_ID) != bool(GOOGLE_CLIENT_SECRET):
    raise RuntimeError("GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET must be set together")

# How long a one-time code (used while logging in with Google, or linking a Google
# account) stays valid, in seconds.
ONE_TIME_CODE_EXPIRY_SECONDS = int(os.getenv("ONE_TIME_CODE_EXPIRY_SECONDS", "60"))

# Signs the cookie used during a Google sign-in. Required when Google is on.
SESSION_SECRET = os.getenv("SESSION_SECRET")
if GOOGLE_LOGIN_ENABLED and not SESSION_SECRET:
    raise RuntimeError("SESSION_SECRET must be set when Google login is on")

# The addresses a *browser* uses for the backend and the frontend. Google redirects
# to PUBLIC_API_URL + "/auth/google/callback", which must be registered with Google
# exactly. `or` also replaces an empty value with the default.
PUBLIC_API_URL = (os.getenv("PUBLIC_API_URL") or "http://localhost:8000").rstrip("/")
PUBLIC_FRONTEND_URL = (
    os.getenv("PUBLIC_FRONTEND_URL") or "http://localhost:8501"
).rstrip("/")


def setup_logging() -> None:
    """Call once from each entry point (the API and the admin command)."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )
