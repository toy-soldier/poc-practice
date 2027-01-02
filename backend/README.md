# Backend

A **FastAPI** backend for login and token-based access.

For database setup and migrations, see `backend/database/README.md`.

## Running it

The commands below are run from `backend/`. The database must be running first
(`docker compose up db -d` from the repo root), and `.env` must exist at the repo
root (see `.env.example`).

*To run the server in development (reloads when a file changes):*

```bash
uv run fastapi dev app/main.py
```

Interactive API docs are then at http://127.0.0.1:8000/docs.

*To run the tests:*

```bash
uv run pytest
```

The coverage report is written to `backend/tests/results/cov_html/index.html`.

## Endpoints

| Method and path | Needs | Purpose |
|---|---|---|
| `POST /auth/login` | **Form data**: `username`, `password` | Returns an access token, a refresh token and `must_change_password`. |
| `POST /auth/refresh` | JSON: `refresh_token` | Returns a new access token. |
| `POST /auth/logout` | JSON: `refresh_token` | Revokes that refresh token. Always answers 204. |
| `POST /auth/change-password` | Access token, JSON: `current_password`, `new_password` | Changes the password and signs the user out everywhere. |
| `GET /me` | Access token | The logged-in user. |

Login takes form data, not JSON, because that is what FastAPI's standard
password-login flow (`OAuth2PasswordRequestForm`) expects.

There is no endpoint to create an account. Accounts come from the administrator
commands below.

## Administrator commands

Run from `backend/`, or with `docker compose exec backend` in Docker:

```bash
uv run python -m app.admin create-user alice --lrn 123456789012
uv run python -m app.admin reset-password alice
```

- **`create-user`** makes an account with a random temporary password, and sets
  `must_change_password`. The username must be 3 to 50 characters. `--lrn` is
  optional and must be exactly 12 digits.
- **`reset-password`** gives an existing user a new temporary password, sets
  `must_change_password`, revokes all their refresh tokens, and removes their
  Google link.
- Both print the temporary password once. Nothing but its hash is stored. A
  refusal (a taken username, a bad LRN, an unknown user) prints a short message
  and exits with code 1, and prints no password.

The logic is in `app/accounts.py`. `app/admin.py` only reads the command line.

## How the tokens work

- **Access token:** a short-lived JWT (15 minutes by default). It is checked with
  the secret key alone, and the client sends it as `Authorization: Bearer <token>`.
- **Refresh token:** a long random string (7 days by default). It is only used to
  get a new access token when the old one expires.
- **Only a hash of the refresh token is stored** (table `refresh_tokens`), so a
  leaked database does not hand out working tokens. Logging out sets `revoked`.
- **Passwords** are stored as Argon2id hashes, never in plain text.
- An access token stays valid until it expires, even after logout or a password
  change (at most 15 minutes). This is accepted. A refresh token stops working at
  once.
- A disabled account is blocked at once on protected endpoints, because the user
  is loaded from the database on every request.

## Notes for reviewers

- **Resetting a password also removes the Google link.** Someone who stole a
  password could link their own Google account and keep signing in with it after
  the reset. The user links Google again from their profile.
- **Failures give identical answers.** A wrong password, an unknown user and a
  disabled user all get the same 401 message. A revoked, expired or unknown
  refresh token also gets one shared message. The point is that an attacker
  cannot tell which check failed, so cannot discover which usernames exist.
  Login also does a dummy password check for unknown users, so the response time
  does not give them away either. The tests compare the response bodies.
- **`must_change_password`.** Accounts created by an administrator start with
  this flag set. Until the user changes the password, every protected endpoint
  answers 403 "Password change required". Only `/auth/change-password` is allowed.
  The check is done on the server, not just in the Streamlit pages.
- **Changing the password** requires the current password, must differ from it,
  and revokes every refresh token the user has.
- **The LRN** (`users.lrn`) is optional, because staff have none, and unique.
  It must be exactly 12 digits. The administrator command checks this, and a
  database CHECK constraint checks it again, in case a row is written by
  something else. Alembic does not detect CHECK constraints, so the migration
  that adds it was written by hand.
- **Request and response shapes** are in `app/schemas/`. They are built on
  SQLModel, but without `table=True` they are only validation models, not
  database tables. The tables are in `app/models/`.

## Python things that may look odd

- `Annotated[Session, Depends(get_session)]` is FastAPI-specific. It means
  "FastAPI supplies this argument for you".
- A name starting with an underscore, such as `_login` or `_make_user`, is meant
  to be used only inside its own file.
- `# noqa: ...` at the end of a line tells the style checker to skip one rule
  on that line. The comment above it says why.
- Curly braces around a `for` loop, as in `{x for x in items}`, build a *set*,
  which keeps each distinct value once. The tests use this to check that all the
  failure responses are identical.

## Tests

Tests live in `backend/tests/`.

- Tests run against a real Postgres, not SQLite, because that is what we deploy
  on.
- The test database is dropped and rebuilt from the Alembic migrations on every
  run, so the migrations get exercised, and `alembic check` catches model drift.
- Its name is the normal database name plus `_test`. `conftest.py` sets this
  before any application code is imported.
- Each test starts from empty tables, because every table is truncated after
  each test. There is no complex transaction logic.
- The only guard is that the drop refuses any database name not ending in
  `_test`.
- `test_security.py` needs no database. `test_auth.py` calls the real endpoints
  through FastAPI's test client. `test_accounts.py` tests the administrator
  commands and the account logic, including running the command as a real
  subprocess. `test_database.py` checks the migrations and the setup script.
  `test_config.py` checks that missing settings stop the application from
  starting.

## Not done yet, on purpose

HTTPS, rate limiting, two-factor authentication, login with an outside provider
(such as Google), refresh-token rotation with reuse detection, and revoking
access tokens before they expire. Usernames are currently case-sensitive.
