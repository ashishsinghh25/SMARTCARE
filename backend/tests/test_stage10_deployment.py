"""Stage 10: the app behind a hosting proxy, with the website on another address and PostgreSQL."""
import json
import os
import re
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from flask import Flask, request

from app import VisitorAddress, register_error_handlers
from app.config.settings import BACKEND_DIR, resolve_database_url, settings
from app.routes import system_routes
from app.services import legacy_store_migration
from app.utils.security import hash_password, verify_password
from conftest import TEST_PASSWORD

PROJECT = Path(BACKEND_DIR).parent
PATIENT = "demo.patient@example.org"


class BrokenEngine:
    def connect(self):
        raise RuntimeError("no database")


def _login(client, identifier, password=TEST_PASSWORD, **kwargs):
    return client.post("/api/auth/login", json={"identifier": identifier, "password": password}, **kwargs)


# ---------------------------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------------------------


def test_live_check_never_asks_the_database(client, monkeypatch):
    monkeypatch.setattr(system_routes, "engine", BrokenEngine())
    assert client.get("/api/health/live").get_json() == {"status": "alive"}
    assert client.get("/api/health").status_code == 503


def test_ready_check_reports_the_database(client, monkeypatch):
    ready = client.get("/api/health/ready")
    assert ready.status_code == 200
    assert ready.get_json() == {"status": "ready", "checks": {"database": True, "schema_current": True}}

    monkeypatch.setattr(system_routes, "database_status", lambda _engine: {"is_current": False})
    old_schema = client.get("/api/health/ready")
    assert old_schema.status_code == 503 and old_schema.get_json()["checks"]["database"] is True

    def unreachable(_engine):
        raise RuntimeError("password=secret host=db.example.org")

    monkeypatch.setattr(system_routes, "database_status", unreachable)
    down = client.get("/api/health/ready")
    assert down.status_code == 503 and down.get_json()["status"] == "not_ready"
    assert "secret" not in down.get_data(as_text=True)


# ---------------------------------------------------------------------------------------------
# Website and server on different addresses
# ---------------------------------------------------------------------------------------------


def test_only_the_configured_website_may_read_answers(client):
    website = settings.CORS_ORIGINS[0]
    allowed = client.get("/api/health/live", headers={"Origin": website})
    assert allowed.headers["Access-Control-Allow-Origin"] == website
    assert "Content-Disposition" in allowed.headers["Access-Control-Expose-Headers"]

    asked = client.options(
        "/api/auth/login",
        headers={"Origin": website, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization,content-type"},
    )
    assert asked.status_code == 200 and "authorization" in asked.headers["Access-Control-Allow-Headers"].lower()

    stranger = client.get("/api/health/live", headers={"Origin": "https://somebody-else.example.org"})
    assert "Access-Control-Allow-Origin" not in stranger.headers


def _settings_with(**env) -> dict:
    code = (
        "import json; from app.config.settings import settings as s, collect_settings_problems as c; "
        "e, w = c(s); print(json.dumps({'cors': s.CORS_ORIGINS, 'header': s.CLIENT_IP_HEADER, 'errors': e, 'warnings': w}))"
    )
    base = {k: v for k, v in os.environ.items() if k not in {"RENDER", "APP_ENV", "CORS_ORIGINS", "CLIENT_IP_HEADER"}}
    out = subprocess.run([sys.executable, "-c", code], cwd=BACKEND_DIR, env={**base, **env}, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=True)
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_settings_on_render():
    online = {
        "RENDER": "true",
        "DATABASE_URL": "postgresql://u:p@db.example.org/smartcare",
        "SECRET_KEY": "a" * 44,
        "JWT_SECRET_KEY": "b" * 44,
        "VAULT_ENCRYPTION_KEY": "c" * 44,
    }
    good = _settings_with(**online, CORS_ORIGINS="https://site.example.org/ , https://second.example.org")
    assert good["errors"] == []
    assert good["cors"] == ["https://site.example.org", "https://second.example.org"]  # no final slash
    assert good["header"] == "CF-Connecting-IP"
    assert not any("CORS_ORIGINS" in w for w in good["warnings"])

    assert any("CORS_ORIGINS" in w for w in _settings_with(**online)["warnings"])
    assert any("CORS_ORIGINS" in e for e in _settings_with(**online, CORS_ORIGINS="*")["errors"])
    assert _settings_with(APP_ENV="development")["header"] == ""  # a visitor could write the header himself


@pytest.mark.parametrize(
    "pasted",
    [
        "postgresql://u:p@ep-x.neon.tech/db?sslmode=require",
        "postgres://u:p@ep-x.neon.tech/db?sslmode=require",
        " 'postgresql://u:p@ep-x.neon.tech/db?sslmode=require' ",
        "psql 'postgresql://u:p@ep-x.neon.tech/db?sslmode=require'",
    ],
)
def test_database_address_is_accepted_as_neon_shows_it(pasted):
    assert resolve_database_url(pasted) == "postgresql://u:p@ep-x.neon.tech/db?sslmode=require"


def test_visitor_address_comes_from_the_hosting_proxy():
    app = Flask(__name__)
    app.add_url_rule("/ip", view_func=lambda: request.remote_addr)
    app.wsgi_app = VisitorAddress(app.wsgi_app, "CF-Connecting-IP")
    client = app.test_client()
    assert client.get("/ip", headers={"CF-Connecting-IP": "203.0.113.7"}).text == "203.0.113.7"
    assert client.get("/ip", headers={"CF-Connecting-IP": "2001:db8::1"}).text == "2001:db8::1"
    for useless in ({}, {"CF-Connecting-IP": "<script>"}, {"X-Forwarded-For": "203.0.113.7"}):
        assert client.get("/ip", headers=useless).text == "127.0.0.1"


# ---------------------------------------------------------------------------------------------
# Sign-in limits: a class on one Wi-Fi
# ---------------------------------------------------------------------------------------------


def test_correct_sign_ins_do_not_use_up_attempts(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    assert [_login(client, PATIENT).status_code for _ in range(35)] == [200] * 35


def test_nobody_can_lock_a_demo_account_for_the_others(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    prankster = {"REMOTE_ADDR": "203.0.113.50"}
    codes = [_login(client, PATIENT, "wrong-password", environ_base=prankster).status_code for _ in range(32)]
    assert codes == [401] * 30 + [429] * 2  # one address still gets only 30 wrong tries
    assert _login(client, PATIENT, environ_base={"REMOTE_ADDR": "203.0.113.51"}).status_code == 200


def test_other_accounts_stay_protected_against_guessing(client, monkeypatch):
    email = f"guess-{uuid.uuid4().hex[:6]}@example.org"
    created = client.post("/api/auth/register", json={"role": "patient", "full_name": "Test Person", "email": email, "password": "A-long-password-1"})
    assert created.status_code == 201
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    for n in range(10):  # from ten different addresses
        assert _login(client, email, "wrong-password", environ_base={"REMOTE_ADDR": f"203.0.113.{n}"}).status_code == 401
    assert _login(client, email, "A-long-password-1", environ_base={"REMOTE_ADDR": "203.0.113.99"}).status_code == 429


def test_registration_limit_can_be_raised_for_a_class(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "REGISTRATIONS_PER_HOUR", 12)
    codes = [client.post("/api/auth/register", json={"role": "patient"}).status_code for _ in range(13)]
    assert codes == [422] * 12 + [429]


def test_passwords_saved_with_the_old_setting_still_work():
    from werkzeug.security import generate_password_hash

    assert verify_password("An-old-password-1", generate_password_hash("An-old-password-1", method="pbkdf2:sha256:1000000"))
    assert hash_password("x" * 12).startswith("pbkdf2:sha256:600000$")


# ---------------------------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------------------------


def test_local_data_file_never_goes_to_an_online_database_by_itself(monkeypatch, tmp_path):
    source = tmp_path / "store.json"
    source.write_text("{}", encoding="utf-8")
    calls = []
    monkeypatch.setattr(settings, "LOCAL_STORE_PATH", str(source))
    monkeypatch.setattr(settings, "LEGACY_JSON_AUTO_IMPORT", True)
    monkeypatch.setattr(settings, "DATABASE_URL", "postgresql://u:p@db.example.org/smartcare")
    monkeypatch.setattr(legacy_store_migration, "import_legacy_store", lambda *a, **k: calls.append(a) or {"status": "already_imported"})
    assert legacy_store_migration.maybe_auto_import_legacy_store() is None and calls == []

    monkeypatch.setattr(settings, "DATABASE_URL", "sqlite:///local.db")
    legacy_store_migration.maybe_auto_import_legacy_store()
    assert len(calls) == 1


def test_characters_postgresql_cannot_store_give_a_clear_answer():
    app = Flask(__name__)
    register_error_handlers(app)

    def fail(text):
        raise ValueError(text)

    app.add_url_rule("/api/nul", "nul", lambda: fail("A string literal cannot contain NUL (0x00) characters."))
    app.add_url_rule("/api/bug", "bug", lambda: fail("something else"))
    client = app.test_client()
    assert client.get("/api/nul").status_code == 400
    bug = client.get("/api/bug")
    assert bug.status_code == 500 and "something else" not in bug.get_data(as_text=True)


# ---------------------------------------------------------------------------------------------
# Nonsense input must get a clear answer, never a crash
# ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("body", [[1, 2], "text", 5, {"identifier": 7, "password": "x"}, {"identifier": ["a"], "password": "x"}, {"identifier": "a\x00b", "password": "x"}])
def test_json_of_the_wrong_shape_is_refused(client, body):
    answer = client.post("/api/auth/login", json=body)
    assert answer.status_code == 422 and answer.get_json()["error_code"] == "VALIDATION_ERROR"


def test_unreadable_page_numbers_do_not_crash_the_search(client):
    for page in ("NaN", "-1", "", "9" * 40, "[]"):
        assert client.get(f"/api/hospitals/search?page={page}&per_page={page}").status_code == 200


def test_a_department_needs_a_text_name_so_the_public_page_keeps_working(client):
    token = _login(client, "demo.hospital@example.org").get_json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    for name in (7, ["Eye care"], {"a": 1}, True, "", "x" * 200):
        assert client.post("/api/hospitals/hosp-1/departments", json={"name": name}, headers=headers).status_code == 422
    assert client.post("/api/hospitals/hosp-1/departments", json={"name": "Eye care test"}, headers=headers).status_code == 201
    for cost in ("cheap", "NaN", -5, 10**30, [1]):
        refused = client.post("/api/hospitals/hosp-1/treatments", json={"treatment_name": "Eye test", "estimated_min_cost": cost}, headers=headers)
        assert refused.status_code == 422
    profile = client.get("/api/hospitals/hosp-1/profile")
    assert profile.status_code == 200 and "Eye care test" in profile.get_data(as_text=True)


# ---------------------------------------------------------------------------------------------
# Deployment files
# ---------------------------------------------------------------------------------------------


def test_deployment_files_fit_the_app(app):
    render = (PROJECT / "render.yaml").read_text(encoding="utf-8")
    lines = [line.strip() for line in render.splitlines()]
    paths = {rule.rule for rule in app.url_map.iter_rules()}
    assert next(line.split(": ")[1] for line in lines if line.startswith("healthCheckPath")) in paths
    assert "--workers 1 " in render and "plan: free" in render
    for secret in ("DATABASE_URL", "SECRET_KEY", "JWT_SECRET_KEY", "VAULT_ENCRYPTION_KEY"):
        assert lines[lines.index(f"- key: {secret}") + 1] in {"sync: false", "generateValue: true"}

    vercel = json.loads((PROJECT / "web" / "vercel.json").read_text(encoding="utf-8"))
    assert vercel["rewrites"][0]["destination"] == "/index.html"
    pages = re.compile(vercel["rewrites"][0]["source"])
    assert pages.fullmatch("/dashboard/patient") and pages.fullmatch("/emergency")
    assert not pages.fullmatch("/assets/old.js") and not pages.fullmatch("/api/health")  # a missing file must stay missing
    headers = {h["key"]: h["value"] for h in vercel["headers"][0]["headers"]}
    # Only the site's own scripts, and Google's sign-in script for "Continue with Google": no inline script, no wildcard.
    assert "script-src 'self' https://accounts.google.com/gsi/client;" in headers["Content-Security-Policy"]
    assert "camera=(self)" in headers["Permissions-Policy"]


def _database_commands(client, send) -> int:
    from sqlalchemy import event

    from app.db.session import engine

    seen = []
    listener = lambda *args: seen.append(args[2])  # noqa: E731
    event.listen(engine, "before_cursor_execute", listener)
    try:
        assert send(client).status_code == 200
    finally:
        event.remove(engine, "before_cursor_execute", listener)
    return len(seen)


def test_hospital_lists_do_not_ask_the_database_for_each_hospital(client):
    """Online every command travels to the database server, so a list must not need more of them with more hospitals."""
    from app.db.models import Hospital, HospitalEmergencyService
    from app.db.session import get_db_session

    requests = (
        lambda c: c.get("/api/hospitals?per_page=100"),
        lambda c: c.get("/api/hospitals?specialty=cardio"),
        lambda c: c.get("/api/hospitals?treatment=heart"),
        lambda c: c.post("/api/maps/emergency-finder", json={"lat": 12.97, "lng": 77.59, "radius_km": 0}),
    )
    before = [_database_commands(client, send) for send in requests]
    ids = [f"hosp-speed-{n}" for n in range(30)]
    with get_db_session() as db:
        for n in ids:
            db.add(Hospital(id=n, name=f"Speed Test {n}", facility_type="Hospital", city="Bengaluru", state="Karnataka", latitude=12.97, longitude=77.59, is_mock_data=True))
            db.add(HospitalEmergencyService(id=f"{n}-emergency", hospital_id=n, emergency_24x7=True))
        db.commit()
    try:
        after = [_database_commands(client, send) for send in requests]
    finally:
        with get_db_session() as db:
            for row in db.query(Hospital).filter(Hospital.id.in_(ids)):
                db.delete(row)
            db.commit()
    assert after == before
    assert max(after) <= 15
