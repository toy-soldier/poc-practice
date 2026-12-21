A **FastAPI** backend.

For database-related stuff (setup and migrations), refer to
`backend/database/README.md`.

The commands below need to be executed from `backend/`:

*To run the server in development:*

```bash
uv run fastapi dev app/main.py
```

*To run tests:*

```bash
uv run pytest
```

Coverage report can be viewed in `backend/tests/results/cov_html/index.html`
