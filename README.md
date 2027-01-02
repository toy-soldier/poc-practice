# POC practice

A practice project: login and token-based access, with a FastAPI backend, a thin
Streamlit frontend and a Postgres database. There is no self-registration: an
administrator creates every account.

- **Frontend:** a Streamlit app in `frontend/` (see `frontend/README.md`)
- **Backend:** a FastAPI app in `backend/` (see `backend/README.md`)
- **Database:** Postgres. Setup and migrations are in `backend/database/` (see
  `backend/database/README.md`)
- **Plans and postponed work:** `TODO.md`

## What you need

- Docker, with Docker Compose
- [uv](https://docs.astral.sh/uv/), only if you run the code outside Docker

## Settings

All settings live in a `.env` file at the repo root. It is never committed.
Copy `.env.example` to `.env` and replace each placeholder.

These must be set (Docker Compose refuses to start without them):

| Setting | What it is |
|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD` | The database login |
| `POSTGRES_DBNAME` | The name of the application's database |
| `JWT_SECRET` | The key that signs access tokens |
| `PGADMIN_DEFAULT_EMAIL`, `PGADMIN_DEFAULT_PASSWORD` | The pgAdmin login |

The other settings in `.env.example` are optional and have defaults, which the
file describes.

To generate a value for `JWT_SECRET`:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

## Run everything in Docker

```bash
docker compose up -d --build
```

This starts four services:

| Service | Address | Notes |
|---|---|---|
| Frontend | http://localhost:8501 | The Streamlit app |
| Backend | http://localhost:8000/docs | The API, with its interactive docs |
| pgAdmin | http://localhost:5050 | Log in with the pgAdmin settings from `.env` |
| Database | `localhost:5432` | Postgres |

All ports are published on `localhost` only.

When the backend container starts, it creates the database and schema if they
do not exist, applies the migrations, and then starts the server. The frontend
waits until the backend is healthy.

The database starts empty, so nobody can log in yet. Create the first user as
described under "Creating users" below.

To connect pgAdmin to the database, add a server with host `db` (not
`localhost`), port `5432`, and the `POSTGRES_USER` and `POSTGRES_PASSWORD` from
`.env`.

Useful commands:

```bash
docker compose ps                 # state of the services (look for "healthy")
docker compose logs -f backend    # follow one service's log
docker compose up -d --build      # rebuild and restart after changing code
docker compose down               # stop everything
```

`docker compose down -v` also deletes the volumes, which erases the database
and pgAdmin's saved settings.

## Run for development

Run only the database in Docker, and the backend and frontend directly. This
reloads the code when a file changes.

```bash
docker compose up -d db pgadmin
```

Then, in two terminals:

```bash
cd backend && uv run fastapi dev app/main.py     # http://127.0.0.1:8000/docs
uv run streamlit run frontend/app.py             # from the repo root
```

The backend and the frontend containers use the same ports (8000 and 8501), so
do not run both ways at once.

Tests (the database must be running):

```bash
cd backend && uv run pytest
```

## Creating users

An administrator creates every account from the command line, and gives the user
a temporary password.

In Docker:

```bash
docker compose exec backend python -m app.admin create-user alice --lrn 123456789012
docker compose exec backend python -m app.admin reset-password alice
```

When running for development, from `backend/`:

```bash
uv run python -m app.admin create-user alice --lrn 123456789012
uv run python -m app.admin reset-password alice
```

- `create-user` takes a username of 3 to 50 characters. `--lrn` is optional: it
  is the learner's 12-digit LRN, and staff have none. Each LRN belongs to one
  user.
- `reset-password` gives an existing user a new temporary password and signs
  them out everywhere. It also removes their Google link. Use it when someone
  forgets their password.
- Each command prints the temporary password once. The database keeps only a
  hash, so it cannot be shown again. Give it to the user in person. The user must
  choose a new password at the first login, and the administrator never learns it.

## Dependencies

There is one `pyproject.toml`, with three dependency groups: `backend`,
`frontend` and `dev`. Each Docker image installs only its own group. A plain
`uv sync` or `uv run` installs all three.

```bash
uv add --group backend <package>     # a backend dependency
uv add --group frontend <package>    # a frontend dependency
uv add --dev <package>               # a development tool, such as a test library
```

A bare `uv add <package>` would put the package where neither image installs
it. After changing dependencies, run `uv lock` and commit `uv.lock`. The Docker
build fails if `uv.lock` is out of date, which is intended.

## Layout

```
backend/              FastAPI app, database setup and migrations, tests
frontend/             Streamlit app
docker-compose.yaml   The whole stack
pyproject.toml        Dependencies, in groups
TODO.md               Plans and postponed work
```