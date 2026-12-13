"""Stage 2 foundation tests: settings, error handling, SQL document store, legacy import, Alembic,
section-by-section seeding, fictional demo identities and process startup."""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, func, inspect, select, text
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from app.config import settings as settings_module
from app.config.settings import (
    BACKEND_DIR,
    DEV_FALLBACK_JWT_SECRET_KEY,
    DEV_FALLBACK_SECRET_KEY,
    collect_settings_problems,
    resolve_app_env,
    resolve_backend_path,
    resolve_database_url,
    validate_runtime_settings,
)
from app.db.models import Base, DocumentRecord

STRONG_A = "a" * 24 + "Zk9!x2Lq"  # 32 chars, not a placeholder
STRONG_B = "b" * 24 + "Pm4#v7Wr"


# ---------------------------------------------------------------------------------------------
# fixtures
# ---------------------------------------------------------------------------------------------


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    """Point the app's engine/session factory at a fresh SQLite file for one test."""
    from app.db import session as db_session

    url = "sqlite:///" + str(tmp_path / "isolated.db").replace("\\", "/")
    eng = create_engine(url, connect_args={"check_same_thread": False, "timeout": 15})
    monkeypatch.setattr(db_session, "engine", eng)
    monkeypatch.setattr(db_session, "SessionLocal", sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False))
    yield eng
    eng.dispose()


def _write_legacy_store(path: Path) -> dict:
    payload = {
        "collections": {
            "users": {
                "user-x1": {"id": "user-x1", "email": "x1@example.org", "role": "patient", "full_name": "Test One"},
                "user-x2": {"id": "user-x2", "email": "x2@example.org", "role": "doctor", "full_name": "Test Two"},
            },
            "appointments": {
                "appt-1": {"id": "appt-1", "patient_user_id": "user-x1", "fee": 0.0, "slot_time": "09:00", "nested": {"a": [1, 2, {"b": None}]}},
            },
            "payments": {"pay-1": {"id": "pay-1", "amount_inr": 800, "status": "paid"}},
        },
        "rtdb": {"ambulance_locations": {"amb-1": {"lat": 12.97, "lng": 77.63}}, "active_trip_tracking": {}},
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    return payload


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run(args, **kwargs) -> subprocess.CompletedProcess:
    """Run a child Python process from the backend folder (stdin closed explicitly: on Windows an
    inherited invalid stdin handle makes subprocess fail before the child even starts)."""
    kwargs.setdefault("timeout", 180)
    return subprocess.run(args, cwd=BACKEND_DIR, stdin=subprocess.DEVNULL, capture_output=True, text=True, **kwargs)


# ---------------------------------------------------------------------------------------------
# settings
# ---------------------------------------------------------------------------------------------


def test_storage_paths_are_anchored_to_backend_not_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert resolve_backend_path("./storage/dev_firestore.json") == str((BACKEND_DIR / "storage" / "dev_firestore.json").resolve())
    url = resolve_database_url("sqlite:///./storage/smartcare_hfr.db")
    assert url.startswith("sqlite:///") and str(BACKEND_DIR / "storage") in url
    assert resolve_database_url("sqlite:///:memory:") == "sqlite:///:memory:"
    assert resolve_database_url("postgres://u:p@host/db") == "postgresql://u:p@host/db"
    absolute = str(tmp_path / "abs.db")
    assert absolute in resolve_database_url("sqlite:///" + absolute)


def test_app_env_resolution():
    assert resolve_app_env({}) == "development"
    assert resolve_app_env({"RENDER": "true"}) == "production"
    assert resolve_app_env({"RENDER": "true", "APP_ENV": "staging"}) == "staging"
    assert resolve_app_env({"FLASK_ENV": "Production"}) == "production"


def _cfg(**overrides):
    base = dict(
        APP_ENV="production",
        IS_PRODUCTION=True,
        DEBUG=False,
        SECRET_KEY=STRONG_A,
        JWT_SECRET_KEY=STRONG_B,
        VAULT_ENCRYPTION_KEY=STRONG_A + "-files",
        DOCUMENT_STORE_BACKEND="sql",
        DATABASE_URL="postgresql://user:pw@neon.example/db",
        ALLOW_SQLITE_IN_PRODUCTION=False,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def test_production_accepts_strong_configuration():
    errors, _warnings = collect_settings_problems(_cfg())
    assert errors == []


@pytest.mark.parametrize(
    "overrides, expected",
    [
        ({"SECRET_KEY": ""}, "SECRET_KEY is not set"),
        ({"JWT_SECRET_KEY": DEV_FALLBACK_JWT_SECRET_KEY}, "JWT_SECRET_KEY uses a placeholder"),
        ({"SECRET_KEY": "CHANGE_ME_TO_A_SECURE_RANDOM_SECRET_KEY_32_CHARS"}, "SECRET_KEY uses a placeholder"),
        ({"SECRET_KEY": "short-but-random-91x"}, "at least 32 characters"),
        ({"VAULT_ENCRYPTION_KEY": ""}, "VAULT_ENCRYPTION_KEY is not set"),
        ({"VAULT_ENCRYPTION_KEY": STRONG_B}, "VAULT_ENCRYPTION_KEY must be different"),
        ({"STORAGE_BACKEND": "ftp"}, "STORAGE_BACKEND must be one of"),
        ({"DEBUG": True}, "FLASK_DEBUG must be off"),
        ({"DATABASE_URL": "sqlite:///D:/x.db"}, "DATABASE_URL points to SQLite"),
        ({"DOCUMENT_STORE_BACKEND": "json"}, "DOCUMENT_STORE_BACKEND=json"),
    ],
)
def test_production_refuses_insecure_configuration(overrides, expected):
    errors, _ = collect_settings_problems(_cfg(**overrides))
    assert any(expected in e for e in errors), errors
    with pytest.raises(RuntimeError, match="Refusing to start"):
        validate_runtime_settings(_cfg(**overrides))


def test_sqlite_in_production_only_with_explicit_opt_in():
    errors, _ = collect_settings_problems(_cfg(DATABASE_URL="sqlite:///D:/x.db", ALLOW_SQLITE_IN_PRODUCTION=True))
    assert errors == []


def test_development_fallback_secrets_only_warn():
    cfg = _cfg(APP_ENV="development", IS_PRODUCTION=False, SECRET_KEY=DEV_FALLBACK_SECRET_KEY, JWT_SECRET_KEY=DEV_FALLBACK_JWT_SECRET_KEY, DEBUG=True, DATABASE_URL="sqlite:///x.db")
    errors, warnings = collect_settings_problems(cfg)
    assert errors == []
    assert len(warnings) == 2


def test_debug_is_off_unless_explicitly_enabled():
    assert settings_module.env_bool("FLASK_DEBUG", False, {}) is False
    assert settings_module.env_bool("FLASK_DEBUG", False, {"FLASK_DEBUG": "1"}) is True
    assert settings_module.env_bool("FLASK_DEBUG", False, {"FLASK_DEBUG": "false"}) is False


# ---------------------------------------------------------------------------------------------
# error handlers
# ---------------------------------------------------------------------------------------------


def _login(client):
    return client.post("/api/auth/login", json={"identifier": "demo.patient@example.org", "password": "SmartCare@2026"})


def test_integrity_error_maps_to_409(client):
    err = IntegrityError("INSERT", {}, Exception("UNIQUE constraint failed: users.email"))
    with patch("app.services.user_service.get_db_session", side_effect=err):
        res = _login(client)
    assert res.status_code == 409
    body = res.get_json()
    assert body["error_code"] == "DATA_CONFLICT" and body["error_id"]


def test_schema_error_is_not_reported_as_outage(client):
    err = OperationalError("SELECT", {}, Exception("no such column: users.new_column"))
    with patch("app.services.user_service.get_db_session", side_effect=err):
        res = _login(client)
    assert res.status_code == 500
    assert res.get_json()["error_code"] == "DATABASE_SCHEMA_ERROR"


def test_connection_failure_is_503(client):
    err = OperationalError("SELECT 1", {}, Exception("could not connect to server"))
    with patch("app.services.user_service.get_db_session", side_effect=err):
        res = _login(client)
    assert res.status_code == 503
    assert res.get_json()["error_code"] == "DATABASE_UNAVAILABLE"


def test_other_database_errors_are_500_database_error(client):
    with patch("app.services.user_service.get_db_session", side_effect=SQLAlchemyError("boom")):
        res = _login(client)
    assert res.status_code == 500
    assert res.get_json()["error_code"] == "DATABASE_ERROR"


def test_unknown_api_route_returns_json_404(client):
    res = client.get("/api/this-route-does-not-exist")
    assert res.status_code == 404
    assert res.get_json()["error_code"] == "NOT_FOUND"


# ---------------------------------------------------------------------------------------------
# SQL document store behaves like the JSON store
# ---------------------------------------------------------------------------------------------


def _strip_times(value):
    if isinstance(value, dict):
        return {k: _strip_times(v) for k, v in value.items() if k not in {"created_at", "updated_at"}}
    if isinstance(value, list):
        return [_strip_times(v) for v in value]
    return value


def _exercise(store):
    out = []
    out.append(store.set_doc("c", "a", {"name": "A", "n": 3, "tags": ["x"]}))
    out.append(store.set_doc("c", "b", {"name": "B", "n": 1, "flag": True}))
    out.append(store.add_doc("c", {"name": "C", "n": 2}, doc_id="z"))
    out.append(store.set_doc("c", "a", {"n": 5, "extra": {"k": [1, 2]}}, merge=True))
    out.append(store.set_doc("c", "b", {"name": "B2"}))  # replace without merge
    out.append(store.set_doc("c", "new", {"name": "N"}, merge=True))  # merge on missing doc
    out.append(store.get_doc("c", "a"))
    out.append(store.get_doc("c", "missing"))
    out.append(store.query("c"))
    out.append(store.query("c", [("name", "==", "C")]))
    out.append(store.query("c", [("name", "in", ["A", "N"])]))
    out.append(store.query("c", [("name", "!=", "C")], order_by="name", descending=True, limit=2))
    out.append(store.run_atomic(lambda s: s.get_doc("c", "z")))
    out.append(store.delete_doc("c", "z"))
    out.append(store.delete_doc("c", "z"))
    out.append(store.query("c", order_by="n"))
    store.rtdb_set("ambulance_locations/amb-1", {"lat": 1.5, "lng": 2.5})
    store.rtdb_set("/ambulance_locations/amb-2/", {"lat": 3.0})
    out.append(store.rtdb_get("ambulance_locations/amb-1"))
    out.append(store.rtdb_get("ambulance_locations"))
    out.append(store.rtdb_get("ambulance_locations/amb-2/lat"))
    out.append(store.rtdb_get("nothing/here"))
    store.set_ephemeral("otp:1", "123456", ttl_seconds=60)
    out.append(store.get_ephemeral("otp:1"))
    store.delete_ephemeral("otp:1")
    out.append(store.get_ephemeral("otp:1"))
    return [_strip_times(v) for v in out]


def test_sql_document_store_matches_json_store_behaviour(tmp_path):
    from app.services.document_store import SqlDocumentStore
    from app.services.firebase_service import LocalFirestoreEmulator

    eng = create_engine("sqlite:///" + str(tmp_path / "docs.db").replace("\\", "/"))
    Base.metadata.create_all(eng, tables=[DocumentRecord.__table__])
    sql_store = SqlDocumentStore(engine=eng)
    json_store = LocalFirestoreEmulator(None)
    assert _exercise(sql_store) == _exercise(json_store)
    # timestamps are maintained like the JSON store
    doc = sql_store.get_doc("c", "a")
    assert doc["created_at"] and doc["updated_at"] and doc["id"] == "a"
    sql_store.reset()
    assert sql_store.query("c") == []
    eng.dispose()


def test_sql_document_store_survives_a_new_store_instance(tmp_path):
    from app.services.document_store import SqlDocumentStore

    eng = create_engine("sqlite:///" + str(tmp_path / "docs.db").replace("\\", "/"))
    Base.metadata.create_all(eng, tables=[DocumentRecord.__table__])
    SqlDocumentStore(engine=eng).set_doc("appointments", "appt-9", {"status": "confirmed"})
    # A new instance (= server restart) still sees the data.
    assert SqlDocumentStore(engine=eng).get_doc("appointments", "appt-9")["status"] == "confirmed"
    eng.dispose()


def test_app_uses_sql_document_store(client):
    from app.services.firebase_service import firebase_gw

    assert firebase_gw.store_backend == "sql"
    assert firebase_gw.store.get_doc("patient_profiles", "user-patient-1") is not None
    # Stage 3: accounts live only in the SQL users table; seeding no longer writes user documents.
    assert firebase_gw.store.get_doc("users", "user-patient-1") is None


# ---------------------------------------------------------------------------------------------
# Alembic
# ---------------------------------------------------------------------------------------------


def test_fresh_database_is_created_by_migrations_matching_models(isolated_db):
    from alembic.autogenerate import compare_metadata
    from alembic.runtime.migration import MigrationContext

    from app.db.migrations import head_revision, init_database

    summary = init_database()
    assert summary["action"] == "upgraded"
    with isolated_db.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == head_revision()
        assert set(Base.metadata.tables) <= set(inspect(conn).get_table_names())
        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
    assert diff == [], f"Models and migrations differ: {diff}"
    assert init_database()["action"] == "none"  # second run is a no-op


def test_legacy_create_all_database_is_stamped_without_losing_rows(isolated_db):
    from app.db.migrations import BASELINE_TABLES, head_revision, init_database
    from app.db.models import UserAccount

    legacy_tables = [t for t in Base.metadata.sorted_tables if t.name in BASELINE_TABLES and t.name != "hospital_place_ids"]
    Base.metadata.create_all(isolated_db, tables=legacy_tables)
    with isolated_db.begin() as conn:
        conn.execute(
            UserAccount.__table__.insert().values(
                id="real-user-1", email="someone@example.org", password_hash="x", full_name="Existing User", role="patient",
                approved_roles=["patient"], verification_status="verified", is_verified=True, is_active=True,
                preferred_language="en", theme_preference="system", extra_data={},
            )
        )
    summary = init_database()
    assert summary["legacy_stamped"] is True
    assert "hospital_place_ids" in summary["legacy_tables_created"]
    with isolated_db.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == head_revision()
        tables = set(inspect(conn).get_table_names())
        assert {"app_documents", "legacy_import_runs", "seed_markers", "hospital_place_ids"} <= tables
        assert conn.execute(text("SELECT full_name FROM users WHERE id='real-user-1'")).scalar() == "Existing User"


def test_migrations_render_for_postgresql():
    """Offline mode renders the full PostgreSQL DDL without needing a server."""
    result = _run([sys.executable, "-m", "alembic", "-x", "db_url=postgresql://user:pw@localhost/smartcare", "upgrade", "head", "--sql"])
    assert result.returncode == 0, result.stderr[-2000:]
    sql = result.stdout
    assert "CREATE TABLE hospitals" in sql and "CREATE TABLE app_documents" in sql
    assert sql.count("CREATE TABLE") == len(Base.metadata.tables) + 1  # + alembic_version


# ---------------------------------------------------------------------------------------------
# legacy JSON import
# ---------------------------------------------------------------------------------------------


def test_legacy_import_is_read_only_complete_and_one_time(isolated_db, tmp_path):
    from app.db.migrations import init_database
    from app.services.document_store import SqlDocumentStore
    from app.services.legacy_store_migration import import_legacy_store, verify_legacy_import

    source = tmp_path / "dev_firestore.json"
    payload = _write_legacy_store(source)
    sha_before = _sha256(source)
    mtime_before = source.stat().st_mtime_ns
    init_database()

    dry = import_legacy_store(str(source), apply=False)
    assert dry["status"] == "dry_run" and dry["documents_to_insert"] == 4 and dry["rtdb_paths_to_insert"] == 2
    with isolated_db.connect() as conn:
        assert conn.execute(select(func.count()).select_from(DocumentRecord.__table__)).scalar() == 0

    applied = import_legacy_store(str(source), apply=True)
    assert applied["status"] == "completed"
    assert applied["documents_to_insert"] == 4 and applied["documents_conflicting"] == 0

    verification = verify_legacy_import(str(source))
    assert verification["status"] == "verified_exact_match"
    assert verification["documents_matched"] == 4 and verification["rtdb_paths_matched"] == 2

    store = SqlDocumentStore(engine=isolated_db)
    assert store.get_doc("appointments", "appt-1") == payload["collections"]["appointments"]["appt-1"]
    assert store.rtdb_get("ambulance_locations/amb-1") == {"lat": 12.97, "lng": 77.63}
    assert store.rtdb_get("active_trip_tracking") == {}
    assert [d["id"] for d in store.query("users")] == ["user-x1", "user-x2"]  # order preserved

    again = import_legacy_store(str(source), apply=True)
    assert again["status"] == "already_imported"

    assert _sha256(source) == sha_before and source.stat().st_mtime_ns == mtime_before


def test_legacy_import_never_overwrites_existing_sql_documents(isolated_db, tmp_path):
    from app.db.migrations import init_database
    from app.services.document_store import SqlDocumentStore
    from app.services.legacy_store_migration import import_legacy_store, verify_legacy_import

    source = tmp_path / "dev_firestore.json"
    _write_legacy_store(source)
    init_database()
    store = SqlDocumentStore(engine=isolated_db)
    store.set_doc("users", "user-x1", {"email": "changed-later@example.org"})

    report = import_legacy_store(str(source), apply=True)
    assert report["documents_conflicting"] == 1
    assert {"collection": "users", "doc_id": "user-x1"} in report["conflicts"]
    assert store.get_doc("users", "user-x1")["email"] == "changed-later@example.org"
    result = verify_legacy_import(str(source))
    assert result["status"] == "verified_with_later_changes" and result["documents_missing"] == 0


def test_startup_auto_import_runs_once(isolated_db, tmp_path, monkeypatch):
    from app.config.settings import settings
    from app.db.migrations import init_database
    from app.services.legacy_store_migration import maybe_auto_import_legacy_store

    source = tmp_path / "dev_firestore.json"
    _write_legacy_store(source)
    init_database()
    monkeypatch.setattr(settings, "LOCAL_STORE_PATH", str(source))
    monkeypatch.setattr(settings, "LEGACY_JSON_AUTO_IMPORT", True)
    first = maybe_auto_import_legacy_store()
    assert first["status"] == "completed" and first["verification"]["status"] == "verified_exact_match"
    assert maybe_auto_import_legacy_store()["status"] == "already_imported"


def test_migration_cli_dry_run_writes_nothing(tmp_path):
    source = tmp_path / "dev_firestore.json"
    _write_legacy_store(source)
    db_file = tmp_path / "cli.db"
    env = {**os.environ, "DATABASE_URL": "sqlite:///" + str(db_file).replace("\\", "/"), "LOCAL_STORE_PATH": str(source)}
    result = _run([sys.executable, "scripts/migrate_legacy_json_store.py"], env=env)
    assert result.returncode == 0, result.stderr[-2000:]
    assert "dry_run" in result.stdout
    assert not db_file.exists() or db_file.stat().st_size == 0

    applied = _run([sys.executable, "scripts/migrate_legacy_json_store.py", "--apply"], env=env)
    assert applied.returncode == 0, applied.stdout[-2000:] + applied.stderr[-2000:]
    assert "verified_exact_match" in applied.stdout
    assert "x1@example.org" not in applied.stdout  # never prints record contents


# ---------------------------------------------------------------------------------------------
# section-by-section seeding
# ---------------------------------------------------------------------------------------------


def _count(eng, model) -> int:
    with eng.connect() as conn:
        return conn.execute(select(func.count()).select_from(model.__table__)).scalar()


def test_seeder_is_idempotent_and_backfills_missing_sections(isolated_db):
    from app.db.hfr_seed import seed_hfr_database
    from app.db.models import (
        AmbulanceDriver,
        AmbulanceLocation,
        AmbulanceProvider,
        AmbulanceUnit,
        Hospital,
        HospitalDepartment,
        HospitalLocation,
        IndiaLocation,
        SeedMarker,
    )

    first = seed_hfr_database()
    assert all(s["status"] != "error" for s in first["sections"]), first
    counts = {m: _count(isolated_db, m) for m in (Hospital, HospitalDepartment, AmbulanceUnit, AmbulanceLocation, HospitalLocation, IndiaLocation)}
    assert counts[Hospital] == 6 and counts[AmbulanceUnit] == 4 and counts[HospitalLocation] == 6 and counts[IndiaLocation] > 300

    second = seed_hfr_database()
    assert {m: _count(isolated_db, m) for m in counts} == counts
    assert all(s["status"] in {"already_applied", "up_to_date"} for s in second["sections"]), second

    # Reproduce the bug found in the audit: a database seeded before the fleet existed (no markers, no fleet).
    with isolated_db.begin() as conn:
        for model in (AmbulanceLocation, AmbulanceUnit, AmbulanceDriver, AmbulanceProvider, SeedMarker):
            conn.execute(model.__table__.delete())
    backfill = {s["section"]: s for s in seed_hfr_database()["sections"]}
    assert backfill["demo.ambulance_fleet.v1"]["status"] == "seeded"
    assert backfill["demo.hfr_hospitals.v1"]["status"] == "existing_rows_recognised"
    assert _count(isolated_db, AmbulanceUnit) == 4 and _count(isolated_db, Hospital) == 6

    # A demo row deliberately deleted later is NOT resurrected.
    with isolated_db.begin() as conn:
        conn.execute(HospitalDepartment.__table__.delete().where(HospitalDepartment.id == "dept-1-2"))
    seed_hfr_database()
    assert _count(isolated_db, HospitalDepartment) == counts[HospitalDepartment] - 1


def test_seed_sections_report_errors_instead_of_hiding_them(isolated_db):
    from app.db.hfr_seed import run_seed_section
    from app.db.migrations import init_database

    init_database()

    def broken(_db):
        raise OperationalError("INSERT", {}, Exception("disk I/O error"))

    result = run_seed_section("test.broken.v1", broken, once=True)
    assert result["status"] == "error" and "disk I/O error" in result["error"]


# ---------------------------------------------------------------------------------------------
# fictional demo identities
# ---------------------------------------------------------------------------------------------


def test_seeded_demo_data_is_fictional(isolated_db):
    from app.db.demo_identity import REAL_INSTITUTION_MARKERS
    from app.db.hfr_seed import seed_hfr_database
    from app.db.models import AmbulanceDriver, AmbulanceUnit, Doctor, Hospital

    seed_hfr_database()
    Session = sessionmaker(bind=isolated_db)
    with Session() as db:
        for h in db.query(Hospital).all():
            assert h.is_mock_data and "(DEMO" in h.name
            assert not any(m in h.name for m in REAL_INSTITUTION_MARKERS), h.name
            assert h.email.endswith("@example.org") and h.phone.startswith("+91-00000-")
            assert "(DEMO ADDRESS)" in h.address
        for d in db.query(Doctor).all():
            assert d.medical_registration_number == "" and d.hpr_id is None
        for u in db.query(AmbulanceUnit).all():
            assert u.vehicle_number.startswith("DEMO-") and u.is_mock_data
        assert all(d.license_number.startswith("DEMO-") for d in db.query(AmbulanceDriver).all())


def test_no_real_institution_names_in_seed_or_mock_sources():
    from app.db.demo_identity import REAL_INSTITUTION_MARKERS

    files = [
        BACKEND_DIR / "app" / "db" / "hfr_seed.py",
        BACKEND_DIR / "app" / "services" / "seed_service.py",
        BACKEND_DIR / "app" / "services" / "abdm_hfr_service.py",
        BACKEND_DIR / "app" / "services" / "hospital_aggregation_service.py",
    ]
    for path in files:
        source = path.read_text(encoding="utf-8")
        found = [m for m in REAL_INSTITUTION_MARKERS if m in source]
        assert not found, f"{path.name} still mentions {found}"


def test_identity_corrections_only_touch_unedited_demo_rows(isolated_db):
    from app.db.demo_identity import DEMO_HOSPITALS, apply_demo_identity_corrections
    from app.db.migrations import init_database
    from app.db.models import Hospital

    init_database()
    legacy = DEMO_HOSPITALS[4]
    Session = sessionmaker(bind=isolated_db, expire_on_commit=False)
    with Session() as db:
        db.add(Hospital(id="hfr-hosp-4", name=legacy.legacy_sql_name, address=legacy.legacy_sql_address, phone="+91 edited by admin",
                        email=legacy.legacy_sql_email, website=legacy.legacy_sql_website, is_mock_data=True))
        db.add(Hospital(id="hfr-hosp-5", name=DEMO_HOSPITALS[5].legacy_sql_name, is_mock_data=False))  # genuine: untouched
        db.commit()

    report = apply_demo_identity_corrections(sql=True, documents=False)
    with Session() as db:
        demo = db.get(Hospital, "hfr-hosp-4")
        assert demo.name == legacy.sql_name and demo.email == legacy.email
        assert demo.phone == "+91 edited by admin"  # an edited field is never overwritten
        assert db.get(Hospital, "hfr-hosp-5").name == DEMO_HOSPITALS[5].legacy_sql_name
    assert any(r["id"] == "hfr-hosp-4" for r in report)
    assert apply_demo_identity_corrections(sql=True, documents=False) == []  # idempotent


def test_document_identity_corrections(client):
    from app.db.demo_identity import DEMO_HOSPITALS, apply_demo_identity_corrections
    from app.models.schemas import DATA_SIMULATED
    from app.services.firebase_service import firebase_gw

    ident = DEMO_HOSPITALS[2]
    store = firebase_gw.store
    store.set_doc("hospitals", "hosp-2", {"name": ident.legacy_doc_name, "email": ident.legacy_doc_email, "data_classification": DATA_SIMULATED}, merge=True)
    apply_demo_identity_corrections(sql=False, documents=True)
    doc = store.get_doc("hospitals", "hosp-2")
    assert doc["name"] == ident.doc_name and doc["email"] == ident.email


# ---------------------------------------------------------------------------------------------
# process startup (wsgi) and deployment files
# ---------------------------------------------------------------------------------------------


def _child_env(tmp_path, **extra):
    env = {k: v for k, v in os.environ.items() if k not in {"SECRET_KEY", "JWT_SECRET_KEY", "RENDER"}}
    env.update(
        APP_ENV="development",
        DATABASE_URL="sqlite:///" + str(tmp_path / "startup.db").replace("\\", "/"),
        LOCAL_STORE_PATH=str(tmp_path / "none.json"),
        LOCAL_VAULT_PATH=str(tmp_path / "vault"),
        LEGACY_JSON_AUTO_IMPORT="false",
        OSM_ENABLE_EXTERNAL_APIS="false",
    )
    env.update(extra)
    return env


def test_wsgi_entry_point_starts(tmp_path):
    code = "import wsgi; print('APP_OK', type(wsgi.app).__name__, len(list(wsgi.app.url_map.iter_rules())))"
    result = _run([sys.executable, "-c", code], env=_child_env(tmp_path))
    assert result.returncode == 0, result.stderr[-3000:]
    assert "APP_OK Flask" in result.stdout


def test_production_start_is_refused_without_secrets(tmp_path):
    result = _run(
        [sys.executable, "-c", "import wsgi"],
        # SQLite is explicitly allowed here so that the only problems are the missing secrets.
        env=_child_env(tmp_path, APP_ENV="production", ALLOW_SQLITE_IN_PRODUCTION="true"),
    )
    assert result.returncode != 0
    assert "Refusing to start SMARTCARE in production" in result.stderr
    assert "SECRET_KEY is not set" in result.stderr


def test_procfile_and_requirements_match_threading_mode():
    procfile = (BACKEND_DIR / "Procfile").read_text(encoding="utf-8")
    assert "wsgi:app" in procfile and "--workers 1" in procfile and "--threads" in procfile
    assert "eventlet" not in procfile
    requirements = (BACKEND_DIR / "requirements.txt").read_text(encoding="utf-8")
    assert "gunicorn" in requirements and "alembic" in requirements
