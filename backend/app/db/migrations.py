"""Schema management with Alembic.

At startup `init_database()`:
1. Fresh, empty database      -> `alembic upgrade head` creates every table.
2. Legacy database (tables created by the old `create_all()`, no `alembic_version` table)
                              -> missing baseline tables/columns are added (nothing is dropped or rewritten),
                                 the database is stamped at `0001_baseline`, then upgraded to head.
3. Alembic-managed database  -> `alembic upgrade head` (a no-op when already current).

Set AUTO_MIGRATE=false to only report pending migrations instead of applying them.
"""
from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any, Optional

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text

from app.config.settings import BACKEND_DIR, settings
from app.db.models import Base

logger = logging.getLogger(__name__)

BASELINE_REVISION = "0001_baseline"

# Exactly the tables created by alembic/versions/0001_baseline_schema.py. A database created by the
# old create_all() contains (a subset of) these tables and is stamped at BASELINE_REVISION.
BASELINE_TABLES = frozenset(
    {
        "ambulance_booking_events",
        "ambulance_bookings",
        "ambulance_drivers",
        "ambulance_locations",
        "ambulance_providers",
        "ambulance_requests",
        "ambulance_tracking_sessions",
        "ambulances",
        "appointment_slots",
        "appointments",
        "disease_specialty_mappings",
        "diseases",
        "doctors",
        "hospital_admins",
        "hospital_api_sync_logs",
        "hospital_departments",
        "hospital_emergency_services",
        "hospital_facilities",
        "hospital_facility_identifiers",
        "hospital_import_batches",
        "hospital_locations",
        "hospital_place_ids",
        "hospital_services",
        "hospital_source_records",
        "hospital_sources",
        "hospital_specialties",
        "hospital_staff",
        "hospital_sync_logs",
        "hospital_treatments",
        "hospital_verification",
        "hospitals",
        "india_locations",
        "location_updates",
        "payments",
        "route_information",
        "users",
        "verification_history",
    }
)


def alembic_config(connection=None) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.attributes["configure_logging"] = False
    if connection is not None:
        cfg.attributes["connection"] = connection
    return cfg


@lru_cache(maxsize=1)
def head_revision() -> str:
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def current_revision(connection) -> Optional[str]:
    return MigrationContext.configure(connection).get_current_revision()


def _engine():
    from app.db import session as db_session

    return db_session.engine


def database_status(engine=None) -> dict[str, Any]:
    """Read-only summary of the schema state (used by the CLI and health reporting)."""
    engine = engine or _engine()
    with engine.connect() as conn:
        tables = set(inspect(conn).get_table_names())
        revision = current_revision(conn) if "alembic_version" in tables else None
    return {
        "dialect": engine.dialect.name,
        "current_revision": revision,
        "head_revision": head_revision(),
        "is_current": revision == head_revision(),
        "legacy_unversioned": revision is None and bool(tables & BASELINE_TABLES),
        "table_count": len(tables - {"alembic_version"}),
    }


def init_database(engine=None) -> dict[str, Any]:
    engine = engine or _engine()
    head = head_revision()
    summary: dict[str, Any] = {"head": head, "action": "none"}

    with engine.begin() as conn:
        tables = set(inspect(conn).get_table_names())
        app_tables = tables & set(Base.metadata.tables)
        current = current_revision(conn) if "alembic_version" in tables else None

        if current is not None and not app_tables:
            # Only the version table is left (e.g. after Base.metadata.drop_all in tests): start over.
            conn.execute(text("DELETE FROM alembic_version"))
            current = None
        summary["from"] = current

        if current == head:
            return summary

        if not settings.AUTO_MIGRATE:
            logger.warning(
                "Database schema is at %s but the code expects %s. Run: python -m alembic upgrade head",
                current or ("unversioned legacy schema" if app_tables else "empty database"),
                head,
            )
            summary["action"] = "pending"
            return summary

        if current is None and app_tables:
            # Legacy database created by create_all(): complete it to the baseline shape, then stamp it.
            from app.db.session import sync_missing_columns

            baseline = [t for t in Base.metadata.sorted_tables if t.name in BASELINE_TABLES]
            missing_tables = sorted(t.name for t in baseline if t.name not in tables)
            Base.metadata.create_all(bind=conn, tables=baseline, checkfirst=True)
            added_columns = sync_missing_columns(conn, BASELINE_TABLES)
            command.stamp(alembic_config(conn), BASELINE_REVISION)
            summary.update(
                legacy_stamped=True,
                legacy_tables_created=missing_tables,
                legacy_columns_added=added_columns,
            )
            logger.info(
                "Existing database recognised and stamped at %s (tables added: %s, columns added: %s). No rows changed.",
                BASELINE_REVISION,
                len(missing_tables),
                len(added_columns),
            )

        command.upgrade(alembic_config(conn), "head")
        summary["action"] = "upgraded"
        logger.info("Database schema upgraded to %s", head)
    return summary
