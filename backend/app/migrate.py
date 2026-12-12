"""Apply the Alembic migrations in backend/migrations.

    python -m app.migrate          # what Docker Compose's `migrate` service runs
    alembic upgrade head           # the same, without the pre-Alembic catch-up below

Databases created before Alembic (by Base.metadata.create_all plus hand-written ADD COLUMN upgrades) have tables
but no alembic_version row. They are brought up to the baseline with the same idempotent ADD COLUMN statements the
old startup code ran, stamped at the baseline revision, and then upgraded like any other database.

On PostgreSQL the whole run holds an advisory lock, so several API workers or containers starting together
migrate once and the others wait.
"""

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, inspect, text

log = logging.getLogger("docintel.migrate")

BACKEND_DIR = Path(__file__).resolve().parent.parent
BASELINE_REVISION = "0001"
ADVISORY_LOCK_ID = 7_310_582_411_046_000_101  # arbitrary, fixed: identifies DocIntel's migration lock

# Columns that pre-Alembic releases added in place after the first release (baseline 0001 includes them).
# Only used to catch up a pre-Alembic database before it is stamped; new columns get a migration instead.
LEGACY_ADDED_COLUMNS: dict[str, dict[str, str]] = {
    "documents": {"processed_at": "TIMESTAMP WITH TIME ZONE", "processing_ms": "INTEGER",
                  "visibility": "VARCHAR(16) NOT NULL DEFAULT 'org'"},
}
# Indexes on those columns: the old in-place upgrade never created them, so only databases built fresh had them
LEGACY_ADDED_INDEXES: dict[str, tuple[str, str]] = {"ix_documents_visibility": ("documents", "visibility")}


def alembic_config(connection: Connection | None = None) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.attributes["configure_logger"] = False  # keep the application's logging setup
    if connection is not None:
        cfg.attributes["connection"] = connection
    return cfg


def _adopt_pre_alembic_database(conn: Connection, cfg: Config) -> None:
    tables = set(inspect(conn).get_table_names())
    if "alembic_version" in tables or "documents" not in tables:
        return  # already managed by Alembic, or an empty database that the baseline will create
    log.info("Database predates Alembic: applying legacy column upgrades and stamping revision %s", BASELINE_REVISION)
    if conn.dialect.name == "postgresql":
        for table, cols in LEGACY_ADDED_COLUMNS.items():
            for name, ddl in cols.items():
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {name} {ddl}"))
        for index, (table, column) in LEGACY_ADDED_INDEXES.items():
            conn.execute(text(f"CREATE INDEX IF NOT EXISTS {index} ON {table} ({column})"))
    conn.commit()
    command.stamp(cfg, BASELINE_REVISION)
    conn.commit()


def upgrade_db(engine: Engine | None = None, revision: str = "head") -> None:
    if engine is None:
        from app.db import engine
    with engine.connect() as conn:
        locked = conn.dialect.name == "postgresql"
        if locked:
            conn.execute(text("SELECT pg_advisory_lock(:id)"), {"id": ADVISORY_LOCK_ID})
            conn.commit()
        try:
            cfg = alembic_config(conn)
            _adopt_pre_alembic_database(conn, cfg)
            command.upgrade(cfg, revision)
            conn.commit()
        finally:
            if locked:
                conn.rollback()
                conn.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": ADVISORY_LOCK_ID})
                conn.commit()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    upgrade_db()
    log.info("Database schema is up to date")
