# Plans

What is done, and what was deliberately postponed.

## Done

- Register, login, refresh, logout, change password and `/me`, with tests.
- `must_change_password` enforced on the server (403 everywhere except
  `/auth/change-password`).
- Streamlit frontend: login, register, forced and normal password change, logout,
  silent token refresh.
- Real-Postgres test setup built from the Alembic migrations.
- Docker: a Dockerfile for the backend and one for the frontend, and a compose
  file that runs the whole stack (database, pgAdmin, backend, frontend).
- One `pyproject.toml` with dependency groups, so each image installs only what
  it needs.
- READMEs for the root, the backend and the frontend, and comments for reviewers.

## Stretch goals, in this order

1. **Login with Google** (OpenID Connect).
   - An admin pre-creates the user with an email. Google login only matches a
     verified email to an existing active user. It never creates accounts.
   - Needs an `email` column, an `oauth_identities` table (user, provider,
     provider user id, unique together), and a library such as Authlib (check
     that it is still the standard choice).
   - Streamlit hand-off: the backend redirects back with a short-lived,
     single-use code that Streamlit exchanges server-side. No tokens in URLs.
   - Tests mock the provider. Rough guess: 8-14 hours.
   - Facebook is not planned: it can return no email or an unverified one.
2. **Refresh-token rotation with reuse detection.** Each refresh issues a new
   refresh token and revokes the old one. Reusing a revoked token revokes the
   whole chain. Needs a `family_id` column and a link to the replacement token
   (new migration). Streamlit must not send two refreshes at once.
3. **`POST /auth/logout-all`.** Takes the access token and revokes every refresh
   token of the user. Today logout ends one session only.

## Production later

- HTTPS.
- Rate limiting: login, refresh, and the current-password check in
  change-password.
- CAPTCHA.
- Two-factor authentication (TOTP): optional per role (admins and teachers
  first), with recovery codes, an admin "reset 2FA" action and attempt lockout.
- Revoking access tokens before they expire (a denylist). Today an access token
  stays valid until it expires, at most 15 minutes. Accepted.
- Log the real reason for each auth failure on the server (nothing logs yet).
  Never log tokens or passwords.
- Decide whether usernames are case-sensitive, before real data exists.
- Cleanup of expired and revoked rows in `refresh_tokens` (for example, delete
  rows that expired more than 30 days ago). Not needed if refresh tokens move to
  Redis, where the TTL does it.
- Redis for refresh tokens with a TTL. Ask what Redis is for in the real system
  first. If they move: index the tokens by user (for revoke-all), and keep a
  revoked marker with a TTL instead of deleting the key (for reuse detection).
- Admin features: admin-created accounts with a temporary password and
  `must_change_password`, password reset (set the flag and revoke tokens),
  roles.
- Staying logged in after a browser refresh (Streamlit loses its session, and
  the tokens are not kept in the browser).
- Pin `UV_VERSION` in both Dockerfiles (it defaults to `latest`).
- Secrets from a secret store (for example Azure Key Vault) instead of
  environment variables in the compose file.
- Migrations run when the backend container starts. With more than one backend
  replica they would race, so run them as a separate step.
- A dedicated `/health` endpoint for the healthchecks (they use `/openapi.json`).
- `ondelete` behaviour on `refresh_tokens.user_id`, if users can ever be deleted.
- OCR of handwritten grade books (dropped for now).

## Decisions already made

- Exceptions: inside an `except`, use a plain `raise`. Use `from None` only when we explicitly want to hide the original error.
- Access token: JWT, 15 minutes. Refresh token: random string, 7 days, only its
  SHA-256 hash is stored.
- No restricted token for the forced password change. The flag is checked on the
  user loaded from the database on every request.
- Logout takes the refresh token and ends one session. Changing the password
  ends all sessions.
- `/auth/change-password` answers 200 with a message (not 202, because the work
  is finished).
- Every auth failure of a kind returns the same message (no information leak).
- Tests use a real Postgres, truncate the tables after each test, and build the
  schema with `alembic upgrade head`.
- One `pyproject.toml` with dependency groups (`backend`, `frontend`, `dev`).
  `uv sync` installs all of them. Each Docker image installs only its own. Add
  packages with `uv add --group backend ...`, `--group frontend ...` or
  `--dev ...`.
- Docker builds use the repo root as their context, with one `.dockerignore` at
  the root. The backend container creates the database and schema, applies the
  migrations, then starts the server.
- For the real POC: import our own modules as modules (`from app import
  security`), and import third-party and standard-library names directly.
- Skipped on purpose: Streamlit tests, downgrade tests, testcontainers.
