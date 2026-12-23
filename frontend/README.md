# Frontend

A thin **Streamlit** client for the backend. It shows forms and messages. All
the rules (password length, who may log in, what a token is worth) live in the
backend, and the frontend never imports backend code. It only talks to the
backend over HTTP.

## Running it

The backend and the database must already be running (see `backend/README.md`).

The command below is run from the **repo root**:

```bash
uv run streamlit run frontend/app.py
```

Streamlit then serves the app at http://localhost:8501 by default.

The backend is expected at `http://127.0.0.1:8000`. To use another address, set
`API_URL` in the environment when starting the app:

```bash
API_URL=http://some-host:8000 uv run streamlit run frontend/app.py
```

This app does not read `.env`. `API_URL` is only needed when the backend is not
on the default address, for example inside Docker.

## Files

| File | What it does |
|---|---|
| `app.py` | The pages: login and register, home, and the password change forms. |
| `api.py` | Every call to the backend, plus the token handling. It knows nothing about the page layout. |

## What the user sees

- **Not logged in:** two tabs, "Log in" and "Register". Registering does not log
  the user in. It shows "Account created" and the user then logs in.
- **Logged in:** "Hello, <username>", a "Log out" button, and a "Change password"
  section.
- **Must change password:** an account created by an administrator starts with
  this flag set. The user sees only a warning and the change-password form (and
  a "Log out" button) until the password is changed.
- **After changing the password:** the backend signs the user out everywhere, so
  the app returns to the login page with the backend's message ("Password
  changed. Please log in again.").
- **Session over:** if the tokens stop working, the app returns to the login
  page with "Your session expired. Please log in again.", shown once.
- **Backend not reachable:** a short error message, with no stack trace.

## How it talks to the backend

- After login, the access token and the refresh token are kept in
  `st.session_state`. That store stays on the Streamlit server, one per browser
  session, and is never sent to the browser.
- Every request to a protected endpoint sends `Authorization: Bearer <access
  token>`.
- When the backend answers 401 (the access token expired), `api.py` asks
  `/auth/refresh` for a new access token and repeats the request **once**. If the
  refresh also fails, the tokens are cleared and the user goes back to the login
  page.
- A 403 "Password change required" switches the app to the forced change page. It
  does **not** try to refresh, because the token is fine.
- Error messages shown to the user are the backend's own messages.
- Every request has a 10-second timeout, so a dead backend cannot hang a page.

## Notes for reviewers

- **Streamlit runs the whole page script again on every click.** That is why the
  state lives in `st.session_state`, and why `st.rerun()` appears after a login,
  a logout or a password change: it redraws the page for the new state.
- **A one-time "flash" message** is stored in `st.session_state`, shown by the
  next page, and removed when read. It is how the login page can say "Password
  changed" after the app moved there from another page.
- **`import api`, not `from frontend import api`.** `streamlit run` puts the
  script's own folder on Python's import path, so a plain `import api` finds the
  neighbouring file.
- **The frontend does not repeat the backend's checks.** It sends what the user
  typed and shows the answer. If the backend's rules change, the frontend needs
  no change.
- **A browser refresh (F5) logs the user out,** because Streamlit starts a new
  session and the tokens are not stored in the browser. This is accepted for now.

## Python things that may look odd

- `class SessionExpired(Exception):` followed by only a docstring is a complete
  class. It exists to be raised and caught by name.
- `try ... except ... else:` runs the `else` part only if nothing was raised. The
  pages use it to act on a successful login or change.
- `raise ApiError(...) from None` replaces the original error with a friendlier
  one, without showing the original in a traceback.
- `**kwargs` in `_send` and `_authorized_request` means "pass along whatever extra
  arguments the caller gave" (for example `json=...` or `data=...`).
- `with st.form("login"):` groups several inputs under one button, so the page
  does not rerun on every keystroke.

## Tests

There are no automated tests for the pages, by decision. The rules are enforced
and tested in the backend (`backend/tests/`), and the frontend only shows the
results.

## Not done yet, on purpose

A Dockerfile, "Log in with Google", and staying logged in after a browser refresh.
See `TODO.md` at the repo root.
