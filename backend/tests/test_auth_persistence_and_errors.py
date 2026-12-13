from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import jwt
from sqlalchemy.exc import OperationalError

from app.config.settings import settings
from app.db.models import UserAccount
from app.db.session import get_db_session
from app.services.firebase_service import firebase_gw
from app.services.seed_service import seed_demo_data


def test_user_registration_persists_in_sql_and_survives_store_reset(client):
    reg = client.post(
        "/api/auth/register",
        json={
            "role": "patient",
            "full_name": "Persistent SQL Patient",
            "email": "sql_persist@example.com",
            "password": "StrongPassword@2026",
        },
    )
    assert reg.status_code == 201
    uid = reg.get_json()["user"]["id"]

    with get_db_session() as db:
        row = db.get(UserAccount, uid)
        assert row is not None
        assert row.email == "sql_persist@example.com"

    # Simulate server memory wipe / restart: clear memory store & re-hydrate from SQL DB
    firebase_gw.store.reset()
    seed_demo_data()

    login = client.post(
        "/api/auth/login",
        json={"identifier": "sql_persist@example.com", "password": "StrongPassword@2026"},
    )
    assert login.status_code == 200
    assert login.get_json()["user"]["id"] == uid


def test_distinct_auth_error_codes_expired_token_and_db_unavailable(client):
    # 1. Invalid credentials -> 401 INVALID_CREDENTIALS
    bad = client.post("/api/auth/login", json={"identifier": "demo.patient@example.org", "password": "NotThePassword"})
    assert bad.status_code == 401
    assert bad.get_json()["error_code"] == "INVALID_CREDENTIALS"
    assert bad.get_json()["error"] == "Incorrect email or password."

    # 2. Expired JWT token -> 401 TOKEN_EXPIRED
    past = datetime.now(timezone.utc) - timedelta(hours=2)
    expired_tok = jwt.encode(
        {"sub": "user-patient-1", "role": "patient", "type": "access", "iat": int(past.timestamp()), "exp": int(past.timestamp())},
        settings.JWT_SECRET_KEY,
        algorithm="HS256",
    )
    exp_res = client.get("/api/auth/profile", headers={"Authorization": f"Bearer {expired_tok}"})
    assert exp_res.status_code == 401
    assert exp_res.get_json()["error_code"] == "TOKEN_EXPIRED"

    # 3. Database failure -> 503 DATABASE_UNAVAILABLE (distinct from network error)
    with patch("app.services.user_service.get_db_session", side_effect=OperationalError("SELECT 1", {}, Exception("DB down"))):
        db_err = client.post("/api/auth/login", json={"identifier": "demo.patient@example.org", "password": "SmartCare@2026"})
        assert db_err.status_code == 503
        assert db_err.get_json()["error_code"] == "DATABASE_UNAVAILABLE"
