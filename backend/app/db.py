from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True, pool_size=10, max_overflow=20)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    """FastAPI dependency."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    """For Celery tasks and scripts."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


# Columns added to existing tables after the first release. create_all() only creates missing
# tables, so these are added in place (idempotent; PostgreSQL syntax).
ADDED_COLUMNS: dict[str, dict[str, str]] = {
    "documents": {"processed_at": "TIMESTAMP WITH TIME ZONE", "processing_ms": "INTEGER",
                  "visibility": "VARCHAR(16) NOT NULL DEFAULT 'org'"},
}


def init_db() -> None:
    from sqlalchemy import text

    from app import models  # noqa: F401  (register tables)

    Base.metadata.create_all(bind=engine)
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            for table, cols in ADDED_COLUMNS.items():
                for name, ddl in cols.items():
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {name} {ddl}"))
