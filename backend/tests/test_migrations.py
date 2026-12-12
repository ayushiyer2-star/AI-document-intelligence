"""Alembic migrations (backend/migrations) must build exactly the schema the models describe.

Runs on SQLite so CI needs no database; PostgreSQL-only steps (advisory lock, legacy ADD COLUMN catch-up) are
skipped there. When you change app/models.py, add a migration (`alembic revision --autogenerate -m "..."`) or
test_migrations_match_models fails.
"""

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

from app import models  # noqa: F401  (register tables)
from app.db import Base
from app.migrate import BASELINE_REVISION, alembic_config, upgrade_db


def _engine(tmp_path):
    return create_engine(f"sqlite:///{tmp_path / 'docintel.db'}")


def _revision(engine) -> str | None:
    with engine.connect() as conn:
        return MigrationContext.configure(conn).get_current_revision()


def test_single_head_and_baseline_is_root():
    script = ScriptDirectory.from_config(alembic_config())
    assert len(script.get_heads()) == 1, "migrations have diverged: run `alembic merge heads`"
    assert script.get_base() == BASELINE_REVISION


def test_migrations_match_models(tmp_path):
    engine = _engine(tmp_path)
    upgrade_db(engine)
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
    assert diff == [], f"models and migrations differ; generate a migration for: {diff}"


def test_upgrade_is_idempotent_and_downgrade_reverses(tmp_path):
    engine = _engine(tmp_path)
    upgrade_db(engine)
    head = ScriptDirectory.from_config(alembic_config()).get_current_head()
    upgrade_db(engine)  # second run is a no-op
    assert _revision(engine) == head

    with engine.connect() as conn:
        command.downgrade(alembic_config(conn), "base")
        conn.commit()
    assert set(inspect(engine).get_table_names()) <= {"alembic_version"}


def test_pre_alembic_database_is_stamped_not_recreated(tmp_path):
    engine = _engine(tmp_path)
    Base.metadata.create_all(engine)  # how databases were built before Alembic
    upgrade_db(engine)  # would fail with "table already exists" if it ran the baseline
    assert _revision(engine) == ScriptDirectory.from_config(alembic_config()).get_current_head()
