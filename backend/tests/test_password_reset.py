"""Forgot password: one-time links by e-mail or made by a Super Admin.

Every test uses the throw-away test database (see conftest.py). No real e-mail is sent: the call to
Brevo is replaced by a fake that records the message.
"""
import time
import uuid

import pytest

from app.config.settings import settings
from app.services import email_service, integration_status, password_reset_service
from app.services.firebase_service import firebase_gw
from conftest import TEST_PASSWORD, TEST_SUPER_ADMIN_EMAIL

NEW_PASSWORD = "Fresh-Password-42"


def _login(client, identifier, password):
    return client.post("/api/auth/login", json={"identifier": identifier, "password": password})


def _hdr(client, identifier, password=TEST_PASSWORD):
    res = _login(client, identifier, password)
    assert res.status_code == 200, res.get_json()
    return {"Authorization": f"Bearer {res.get_json()['access_token']}"}


def _new_patient(client):
    email = f"reset-{uuid.uuid4().hex[:8]}@example.org"
    res = client.post(
        "/api/auth/register",
        json={"role": "patient", "full_name": "Reset Patient", "email": email, "password": "Old-Password-1"},
    )
    assert res.status_code == 201, res.get_json()
    return res.get_json()["user"]["id"], email


class _Answer:
    def __init__(self, status, body=None):
        self.status_code, self.ok, self._body = status, 200 <= status < 300, body or {}

    def json(self):
        return self._body


@pytest.fixture
def mailbox(monkeypatch):
    """Turns e-mail on with a fake Brevo. Every accepted message lands in the returned list."""
    sent = []

    def fake_post(url, headers=None, json=None, timeout=None):
        assert url == email_service.BREVO_SEND_URL and headers["api-key"] == "test-key"
        sent.append(json)
        return _Answer(201, {"messageId": "fake"})

    monkeypatch.setattr(settings, "BREVO_API_KEY", "test-key")
    monkeypatch.setattr(settings, "MAIL_FROM_EMAIL", "sender@example.org")
    monkeypatch.setattr(settings, "PUBLIC_WEB_URL", "https://smartcare.example.org")
    monkeypatch.setattr(email_service.requests, "post", fake_post)
    return sent


def _token_from(message):
    text = message["textContent"]
    start = text.index("https://smartcare.example.org/reset-password#token=") + len("https://smartcare.example.org/reset-password#token=")
    return text[start:].split()[0]


def test_without_email_service_the_request_says_so(client):
    res = client.post("/api/auth/password-reset/request", json={"email": "demo.patient@example.org"})
    assert res.status_code == 503
    body = res.get_json()
    assert body["error_code"] == "PASSWORD_RESET_EMAIL_NOT_CONFIGURED" and body["integration_status"] == "NOT_CONFIGURED"
    assert "administrator" in body["error"]


def test_email_link_resets_the_password_once_and_ends_old_sessions(client, mailbox):
    user_id, email = _new_patient(client)
    old_session = _hdr(client, email, "Old-Password-1")
    assert client.get("/api/auth/profile", headers=old_session).status_code == 200

    res = client.post("/api/auth/password-reset/request", json={"email": email.upper()})
    assert res.status_code == 200 and res.get_json()["status"] == "sent_if_account_exists"
    assert len(mailbox) == 1 and mailbox[0]["to"] == [{"email": email}]
    token = _token_from(mailbox[0])

    # Only the hash is stored, never the token itself.
    stored = firebase_gw.store.query("password_resets", [("user_id", "==", user_id)])
    assert len(stored) == 1 and token not in str(stored)

    # A refused new password does not use up the link.
    short = client.post("/api/auth/password-reset/confirm", json={"token": token, "new_password": "short"})
    assert short.status_code == 422
    demo_pw = client.post("/api/auth/password-reset/confirm", json={"token": token, "new_password": TEST_PASSWORD})
    assert demo_pw.status_code == 422

    done = client.post("/api/auth/password-reset/confirm", json={"token": token, "new_password": NEW_PASSWORD})
    assert done.status_code == 200, done.get_json()

    assert _login(client, email, "Old-Password-1").status_code == 401
    assert _login(client, email, NEW_PASSWORD).status_code == 200
    ended = client.get("/api/auth/profile", headers=old_session)
    assert ended.status_code == 401 and ended.get_json()["error_code"] == "TOKEN_REVOKED"
    assert client.get("/api/auth/profile", headers=_hdr(client, email, NEW_PASSWORD)).status_code == 200

    again = client.post("/api/auth/password-reset/confirm", json={"token": token, "new_password": "Another-Password-9"})
    assert again.status_code == 400 and again.get_json()["error_code"] == "RESET_LINK_INVALID"
    assert firebase_gw.store.query("password_resets", [("user_id", "==", user_id)]) == []

    logs = firebase_gw.store.query("audit_logs", [("resource_id", "==", user_id)])
    assert {"PASSWORD_RESET_EMAIL_SENT", "PASSWORD_RESET_COMPLETED"} <= {l["action"] for l in logs}
    assert token not in str(logs)


def test_unknown_and_demo_addresses_get_the_same_answer_and_no_email(client, mailbox):
    unknown = client.post("/api/auth/password-reset/request", json={"email": f"nobody-{uuid.uuid4().hex[:6]}@example.org"})
    demo = client.post("/api/auth/password-reset/request", json={"email": "demo.patient@example.org"})
    admin = client.post("/api/auth/password-reset/request", json={"email": TEST_SUPER_ADMIN_EMAIL})
    _user_id, email = _new_patient(client)
    real = client.post("/api/auth/password-reset/request", json={"email": email})
    assert unknown.status_code == demo.status_code == admin.status_code == real.status_code == 200
    assert unknown.get_json() == demo.get_json() == admin.get_json() == real.get_json()
    assert [m["to"] for m in mailbox] == [[{"email": email}]]
    assert _login(client, "demo.patient@example.org", TEST_PASSWORD).status_code == 200


def test_a_new_link_cancels_the_older_one(client, mailbox):
    _user_id, email = _new_patient(client)
    for _ in range(2):
        assert client.post("/api/auth/password-reset/request", json={"email": email}).status_code == 200
    first, second = _token_from(mailbox[0]), _token_from(mailbox[1])
    old = client.post("/api/auth/password-reset/confirm", json={"token": first, "new_password": NEW_PASSWORD})
    assert old.status_code == 400 and old.get_json()["error_code"] == "RESET_LINK_INVALID"
    assert client.post("/api/auth/password-reset/confirm", json={"token": second, "new_password": NEW_PASSWORD}).status_code == 200


def test_an_expired_link_is_refused(client, mailbox, monkeypatch):
    _user_id, email = _new_patient(client)
    client.post("/api/auth/password-reset/request", json={"email": email})
    token = _token_from(mailbox[0])
    later = time.time() + settings.PASSWORD_RESET_TTL_MINUTES * 60 + 5
    monkeypatch.setattr(password_reset_service.time, "time", lambda: later)
    res = client.post("/api/auth/password-reset/confirm", json={"token": token, "new_password": NEW_PASSWORD})
    assert res.status_code == 400 and res.get_json()["error_code"] == "RESET_LINK_EXPIRED"
    monkeypatch.undo()
    assert _login(client, email, "Old-Password-1").status_code == 200


def test_bad_tokens_are_refused(client):
    for token in ["", "short", "x" * 43, None, 12345, "a b c" * 10]:
        res = client.post("/api/auth/password-reset/confirm", json={"token": token, "new_password": NEW_PASSWORD})
        assert res.status_code == 400 and res.get_json()["error_code"] == "RESET_LINK_INVALID"


def test_when_brevo_refuses_the_person_is_told_and_the_link_is_cancelled(client, monkeypatch):
    monkeypatch.setattr(settings, "BREVO_API_KEY", "test-key")
    monkeypatch.setattr(settings, "MAIL_FROM_EMAIL", "sender@example.org")
    monkeypatch.setattr(email_service.requests, "post", lambda *a, **k: _Answer(400, {"code": "invalid_parameter"}))
    user_id, email = _new_patient(client)
    res = client.post("/api/auth/password-reset/request", json={"email": email})
    assert res.status_code == 502 and res.get_json()["error_code"] == "EMAIL_NOT_SENT"
    assert firebase_gw.store.query("password_resets", [("user_id", "==", user_id)]) == []
    status = {i["key"]: i for i in integration_status.integration_list()}["email"]
    assert status["status"] == "ERROR"


def test_email_status_is_never_live_just_because_a_key_exists(client, mailbox):
    from app.services import integration_health

    integration_health.reset()
    assert {i["key"]: i["status"] for i in integration_status.integration_list()}["email"] == "DEMO"
    _user_id, email = _new_patient(client)
    client.post("/api/auth/password-reset/request", json={"email": email})
    assert {i["key"]: i["status"] for i in integration_status.integration_list()}["email"] == "LIVE"


def test_requests_are_rate_limited(client, mailbox, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    _user_id, email = _new_patient(client)
    for _ in range(3):
        assert client.post("/api/auth/password-reset/request", json={"email": email}).status_code == 200
    blocked = client.post("/api/auth/password-reset/request", json={"email": email})
    assert blocked.status_code == 429 and len(mailbox) == 3


def test_super_admin_makes_a_link_that_the_person_uses(client):
    user_id, email = _new_patient(client)
    admin = _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    url = f"/api/admin/users/{user_id}/password-reset-link"

    assert client.post(url, json={}, headers=admin).status_code == 422  # a reason is required
    patient = _hdr(client, "demo.patient@example.org")
    assert client.post(url, json={"reason": "x"}, headers=patient).status_code == 403
    assert client.post(url, json={"reason": "x"}).status_code == 401

    res = client.post(url, json={"reason": "Forgot the password, asked at the desk"}, headers=admin)
    assert res.status_code == 201, res.get_json()
    body = res.get_json()
    assert body["valid_minutes"] == settings.PASSWORD_RESET_TTL_MINUTES and body["expires_at"]
    # Making the link does not change the password.
    assert _login(client, email, "Old-Password-1").status_code == 200

    done = client.post("/api/auth/password-reset/confirm", json={"token": body["token"], "new_password": NEW_PASSWORD})
    assert done.status_code == 200
    assert _login(client, email, NEW_PASSWORD).status_code == 200

    logs = firebase_gw.store.query("audit_logs", [("action", "==", "PASSWORD_RESET_LINK_CREATED"), ("resource_id", "==", user_id)])
    assert len(logs) == 1 and logs[0]["metadata"] == {"reason": "Forgot the password, asked at the desk"}
    assert body["token"] not in str(firebase_gw.store.query("audit_logs"))
    notes = firebase_gw.store.query("notifications", [("user_id", "==", user_id)])
    assert {"A password reset link was made", "Your password was changed"} <= {n["title"] for n in notes}


def test_super_admin_cannot_make_links_for_demo_admin_or_own_accounts(client):
    admin = _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    demo_id = client.post("/api/auth/login", json={"identifier": "demo.patient@example.org", "password": TEST_PASSWORD}).get_json()["user"]["id"]
    admin_id = client.get("/api/auth/profile", headers=admin).get_json()["user"]["id"]

    demo = client.post(f"/api/admin/users/{demo_id}/password-reset-link", json={"reason": "x"}, headers=admin)
    assert demo.status_code == 403 and demo.get_json()["error_code"] == "DEMO_ACCOUNT"
    own = client.post(f"/api/admin/users/{admin_id}/password-reset-link", json={"reason": "x"}, headers=admin)
    assert own.status_code == 403 and own.get_json()["error_code"] == "SELF_CHANGE_FORBIDDEN"
    missing = client.post("/api/admin/users/no-such-user/password-reset-link", json={"reason": "x"}, headers=admin)
    assert missing.status_code == 404

    other_admin = {"id": "x", "role": "super_admin", "is_active": True, "email": "other@example.org"}
    assert password_reset_service.reset_not_allowed(other_admin)[0] == "SUPER_ADMIN_PROTECTED"
    suspended = {"id": "y", "role": "patient", "is_active": False, "email": "s@example.org"}
    assert password_reset_service.reset_not_allowed(suspended)[0] == "ACCOUNT_INACTIVE"


def test_sessions_from_before_this_change_keep_working(client):
    """Sign-in tokens made before password versions existed carry no "pwv"; they must stay valid."""
    from app.utils.security import create_access_token

    user_id, _email = _new_patient(client)
    old_style = create_access_token(user_id, "patient")
    assert client.get("/api/auth/profile", headers={"Authorization": f"Bearer {old_style}"}).status_code == 200
