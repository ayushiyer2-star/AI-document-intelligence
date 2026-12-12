# Database migrations

Alembic manages the DocIntel PostgreSQL schema. Run these from `backend/`; the database comes from `DATABASE_URL`
(the same setting the API uses), so nothing needs to be configured in `alembic.ini`.

| Task | Command |
| --- | --- |
| Apply all migrations (also adopts a pre-Alembic database) | `python -m app.migrate` |
| Show the current revision | `alembic current` |
| Show the history | `alembic history --verbose` |
| Create a migration from model changes | `alembic revision --autogenerate -m "short description"` |
| Check that the models need no new migration | `alembic check` |
| Preview the SQL without running it | `alembic upgrade head --sql` |
| Roll back one migration | `alembic downgrade -1` |

With Docker Compose: `docker compose run --rm migrate alembic current` (or any command above).

## How it runs

- `docker compose up` starts the one-shot `migrate` service (`python -m app.migrate`); `api` and `worker` wait for it to
  exit successfully. If a migration fails, the API does not start, and `docker compose logs migrate` shows why.
- Outside Docker, the API applies migrations at startup unless `MIGRATE_ON_STARTUP=false`.
- `app.migrate` holds a PostgreSQL advisory lock while it runs, so several processes starting together migrate once.

## Pre-Alembic databases

Before Alembic, the schema came from `Base.metadata.create_all()` plus a few `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`
statements at startup. Revision `0001` (baseline) is exactly that schema. When `app.migrate` finds DocIntel tables but
no `alembic_version` table, it runs those old column upgrades (and the `ix_documents_visibility` index they never
created), stamps the database at `0001` instead of running the baseline, and then upgrades to the latest revision.
Data is left untouched.

Plain `alembic upgrade head` does not do this adoption step, so use `python -m app.migrate` the first time.

## Writing migrations

1. Change `app/models.py`.
2. `alembic revision --autogenerate -m "..."` against a database that is at the latest revision.
3. Read the generated file. Autogenerate misses some things (renames look like drop + add, server defaults and
   data changes are not generated), so adjust it by hand.
4. For a new `NOT NULL` column on a table that has rows, give it a `server_default` or backfill it before adding the
   constraint.
5. `alembic upgrade head`, then `alembic downgrade -1` and `alembic upgrade head` again to check both directions.

`tests/test_migrations.py` builds the schema from the migrations and fails if it differs from the models, and if the
history ever has more than one head.
