Generic single-database configuration.  Execute all commands from the `backend/` folder.

There is an initial setup script provided, to create the database and schema
if they don't exist.  It is idempotent and is safe to run on every deploy.
Run it using:

```bash
uv run python -m database.setup
```

Alembic is used to manage the database migrations.
There are a few notable differences with other common Alembic setups:

- In `backend/database/migrations/script.py.mako`, there's an additional `import sqlmodel`
so generated migrations don't fail with a **NameError**.
- In `backend/alembic.ini`, the key `sqlalchemy.url` is unused.  The key `script_location`
is set to `%(here)s/database/migrations`.
- The script `backend/database/migrations/env.py` is rewritten to use the URLs
defined in `backend/app/config.py`.
- The file `backend/app/models/__init__.py` explicitly lists the models
to be used for database migration.

*To create a new database migration:*

```bash
uv run alembic revision --autogenerate -m "<message>"
```

*To execute the latest migration (make sure to read the migration script first):*

```bash
uv run alembic upgrade head
```

*To determine the database's current migration id:*

```bash
uv run alembic current
```

*To undo the most recent migration:*

```bash
uv run alembic downgrade -1
```
