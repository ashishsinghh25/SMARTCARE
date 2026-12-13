"""SQLAlchemy engine/session management.

The demo/reference seed that used to live here moved to app/db/hfr_seed.py (section-by-section
backfill). `seed_hfr_database` and `init_hfr_db` are still importable from this module for
backwards compatibility.
"""
import os
from contextlib import contextmanager

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.config.settings import settings
from app.db.models import Base

SQLITE_BUSY_TIMEOUT_SECONDS = 15


def _make_engine(db_url: str = None):
    db_url = db_url or settings.DATABASE_URL
    if db_url.startswith("sqlite"):
        database = make_url(db_url).database or ""
        if database and database != ":memory:" and not database.startswith("file:"):
            os.makedirs(os.path.dirname(os.path.abspath(database)), exist_ok=True)
        return create_engine(
            db_url,
            connect_args={"check_same_thread": False, "timeout": SQLITE_BUSY_TIMEOUT_SECONDS},
            future=True,
        )
    # PostgreSQL (Neon) goes to sleep when nobody uses it and then closes its connections. Every connection
    # is therefore tested before use and replaced when it is older than 5 minutes.
    return create_engine(
        db_url,
        pool_pre_ping=True,
        pool_recycle=300,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_timeout=settings.DB_POOL_TIMEOUT_SECONDS,
        connect_args={"connect_timeout": 15, "application_name": "smartcare"},
        future=True,
    )


engine = _make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


@contextmanager
def get_db_session():
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def sync_missing_columns(connection, table_names=None) -> list[str]:
    """Add ORM columns that are missing from existing tables (legacy databases only).

    Used once, before a pre-Alembic database is stamped at the baseline revision. Columns are added as
    nullable without constraints, exactly like the previous ad-hoc behaviour; nothing is dropped.
    """
    insp = inspect(connection)
    existing_tables = set(insp.get_table_names())
    dialect = connection.dialect
    added: list[str] = []
    for tbl_name, tbl in Base.metadata.tables.items():
        if tbl_name not in existing_tables or (table_names is not None and tbl_name not in table_names):
            continue
        exist_cols = {c["name"] for c in insp.get_columns(tbl_name)}
        for col in tbl.columns:
            if col.name in exist_cols:
                continue
            col_type = col.type.compile(dialect=dialect)
            if dialect.name == "sqlite" and col_type.upper() == "JSON":
                col_type = "TEXT"
            connection.execute(text(f"ALTER TABLE {tbl_name} ADD COLUMN {col.name} {col_type}"))
            added.append(f"{tbl_name}.{col.name}")
    return added


def _sync_missing_columns() -> None:
    """Backwards-compatible wrapper (previous public behaviour)."""
    with engine.begin() as conn:
        sync_missing_columns(conn)


def init_hfr_db() -> dict:
    """Bring the database schema to the latest Alembic revision (see app/db/migrations.py)."""
    from app.db.migrations import init_database

    return init_database()


def seed_hfr_database() -> dict:
    """Idempotent, section-by-section seed of reference + demo data (see app/db/hfr_seed.py)."""
    from app.db.hfr_seed import seed_hfr_database as _seed

    return _seed()
