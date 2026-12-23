# Build from the repo root, which is the build context:
#   docker build -f frontend/Dockerfile .
# (docker compose does this for you.)

# Pin this to the output of `uv --version` on your machine.
ARG UV_VERSION=0.14.0
FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv

FROM python:3.13-slim

COPY --from=uv /uv /bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1

WORKDIR /app

# 1. Dependencies only: just the frontend group, so no FastAPI or database code.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --only-group frontend

# 2. The code.
COPY frontend/ ./frontend/

ENV PATH="/app/.venv/bin:$PATH"

RUN useradd --create-home --uid 1000 app
USER app

# `streamlit run` puts the script's folder on the import path, so this works
# from here.
WORKDIR /app/frontend
EXPOSE 8501

# Headless: no browser to open, and no first-run prompt. Usage statistics off.
CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true", "--browser.gatherUsageStats=false"]
