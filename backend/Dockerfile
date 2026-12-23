# Build from the repo root, which is the build context:
#   docker build -f backend/Dockerfile .
# (docker compose does this for you.)

# Pin this to the output of `uv --version` on your machine.
ARG UV_VERSION=0.14.0
FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv

FROM python:3.13-slim

COPY --from=uv /uv /bin/uv

# Compile bytecode while installing, copy packages instead of linking them, and
# never download a Python: the base image already has the right one.
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1

WORKDIR /app

# 1. Dependencies only. This layer is rebuilt only when pyproject.toml or
#    uv.lock change. `--locked` fails the build if the lock file is out of date.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --only-group backend

# 2. The code. (.dockerignore keeps .env, tests and caches out.)
COPY backend/ ./backend/

# Use the virtual environment that uv created.
ENV PATH="/app/.venv/bin:$PATH"

# Do not run as root.
RUN useradd --create-home --uid 1000 app
USER app

# The code imports `app.*` and `database.*`, so it must run from backend/.
WORKDIR /app/backend
EXPOSE 8000

# Create the database and schema if needed (safe to repeat), apply the
# migrations, then start the server. `exec` lets the server receive stop signals.
CMD ["sh", "-c", "python -m database.setup && alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
