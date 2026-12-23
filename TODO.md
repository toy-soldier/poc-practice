# Plans

What is done, what comes next, and what was deliberately postponed.

## Done

- Register, login, refresh, logout, change password and `/me`, with tests.
- `must_change_password` enforced on the server (403 everywhere except
  `/auth/change-password`).
- Streamlit frontend: login, register, forced and normal password change, logout,
  silent token refresh.
- Real-Postgres test setup built from the Alembic migrations.

## Next

- [ ] Root `README.md`: add the Streamlit command
  (`uv run streamlit run frontend/app.py`), mention the optional `API_URL`, and
  reword "the whole application stack" (the compose file only has Postgres and
  pgAdmin for now).
- [X] `uv add requests` (the frontend uses it directly).
- [X] Run `uv run ruff check`. If it flags the imports below the environment
  block in `backend/tests/conftest.py`, put back `# noqa: E402`.
- [X] Delete `backend/tests/README.md` (merged into `backend/README.md`).
- [ ] Comment pass for the reviewer, once the code settles: `raise ... from`,
  `# noqa`, the `lambda` in `test_config.py`, `Annotated[..., Depends(...)]`.
- [X] Dockerfiles for backend and frontend, built from the repo root (follow uv's
  Docker docs), then add them to the compose file. Inside containers use
  `POSTGRES_HOST=db` and `API_URL=http://backend:8000`.
- [ ] Optional: a volume for pgAdmin, so its server settings survive a recreate.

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
- Redis for refresh tokens with a TTL. Ask what Redis is for in the real system
  first. Reuse detection would need a "used" marker on the key.
- Admin features: admin-created accounts with a temporary password and
  `must_change_password`, password reset (set the flag and revoke tokens),
  roles.
- `ondelete` behaviour on `refresh_tokens.user_id`, if users can ever be deleted.
- OCR of handwritten grade books (dropped for now).

## Decisions already made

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
- For the real POC: import our own modules as modules (`from app import
  security`), and import third-party and standard-library names directly.
- Cleanup of expired and revoked rows in `refresh_tokens` (for example,
  delete rows that expired more than 30 days ago). Not needed if
  refresh tokens move to Redis, where the TTL does it.
- If refresh tokens move to Redis: index the tokens by user (for revoke-all), 
  and keep a revoked marker with a TTL instead of deleting the key (for reuse detection).
- Skipped on purpose: Streamlit tests, downgrade tests, testcontainers.
