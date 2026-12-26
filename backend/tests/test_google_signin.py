"""Continue with Google, for patients.

Google is never called: tokens are signed here with a throw-away key, and the server's request for
Google's public keys is answered with that key. So the real signature, audience and expiry checks run.
"""
import json
import time
import uuid

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from app.config.settings import settings
from app.services import google_signin_service, integration_health, integration_status
from app.services.firebase_service import firebase_gw
from app.services.user_service import get_user, update_user

CLIENT_ID = "1234567890-smartcaretest.apps.googleusercontent.com"
KEY_ID = "test-key-1"


def _make_key():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test")])
    now = __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
    cert = (
        x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(1).not_valid_before(now - __import__("datetime").timedelta(days=1))
        .not_valid_after(now + __import__("datetime").timedelta(days=1)).sign(key, hashes.SHA256())
    )
    pem_key = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    return pem_key, cert.public_bytes(serialization.Encoding.PEM).decode()


PEM_KEY, PEM_CERT = _make_key()


def token(email="new.person@gmail.com", sub="1001", *, verified=True, audience=CLIENT_ID, expires_in=600, issuer="https://accounts.google.com", name="Asha Rao"):
    from google.auth import crypt, jwt

    now = int(time.time())
    claims = {"iss": issuer, "aud": audience, "sub": sub, "email": email, "email_verified": verified, "name": name, "iat": now - 5, "exp": now + expires_in}
    return jwt.encode(crypt.RSASigner.from_string(PEM_KEY, KEY_ID), claims).decode()


class _KeysAnswer:
    status = 200
    headers = {}
    data = json.dumps({KEY_ID: PEM_CERT}).encode()


@pytest.fixture
def google(monkeypatch):
    """Google sign-in switched on; Google's public keys are the test key."""
    from google.auth.transport import requests as google_requests

    calls = []

    class FakeRequest:
        def __call__(self, url, method="GET", **kwargs):
            calls.append(url)
            assert url.startswith("https://www.googleapis.com/oauth2/")
            return _KeysAnswer()

    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", CLIENT_ID)
    monkeypatch.setattr(google_requests, "Request", FakeRequest)
    integration_health.reset()
    return calls


def _sign_in(client, credential):
    return client.post("/api/auth/google", json={"credential": credential})


def test_without_a_client_id_the_button_is_off_and_sign_in_is_refused(client):
    assert client.get("/api/auth/google/config").get_json() == {"configured": False, "client_id": None}
    res = _sign_in(client, token())
    assert res.status_code == 503 and res.get_json()["error_code"] == "GOOGLE_SIGNIN_NOT_CONFIGURED"
    item = next(i for i in integration_status.integration_list() if i["key"] == "google_signin")
    assert item["status"] == "NOT_CONFIGURED"


def test_a_new_google_user_gets_a_patient_account(client, google):
    assert client.get("/api/auth/google/config").get_json() == {"configured": True, "client_id": CLIENT_ID}
    email = f"new.{uuid.uuid4().hex[:8]}@gmail.com"
    res = _sign_in(client, token(email, sub="2001"))
    body = res.get_json()
    assert res.status_code == 201 and body["new_account"] is True and google  # Google's keys were asked for
    user = body["user"]
    assert user["email"] == email and user["role"] == "patient" and user["full_name"] == "Asha Rao" and "password_hash" not in user
    assert "2001" not in json.dumps(user)  # Google's account number is kept only as a fingerprint
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    assert client.get("/api/auth/profile", headers=headers).status_code == 200
    assert firebase_gw.store.get_doc("patient_profiles", user["id"])["emergency_qr_enabled"] is True
    # The next time: the same account, signed in.
    again = _sign_in(client, token(email, sub="2001"))
    assert again.status_code == 200 and again.get_json()["new_account"] is False and again.get_json()["user"]["id"] == user["id"]
    item = next(i for i in integration_status.integration_list() if i["key"] == "google_signin")
    assert item["status"] == "LIVE"


def test_an_existing_patient_is_signed_in_and_the_google_account_is_remembered(client, google):
    email = f"pat.{uuid.uuid4().hex[:8]}@gmail.com"
    reg = client.post("/api/auth/register", json={"role": "patient", "full_name": "Ravi Kumar", "email": email, "password": "Patient-Pass-1"})
    user_id = reg.get_json()["user"]["id"]
    res = _sign_in(client, token(email.upper(), sub="3001"))
    assert res.status_code == 200 and res.get_json()["user"]["id"] == user_id
    # Someone else's Google account with the same address (a reused address) is refused.
    other = _sign_in(client, token(email, sub="3002"))
    assert other.status_code == 403 and other.get_json()["error_code"] == "GOOGLE_ACCOUNT_MISMATCH"
    # The password still works.
    assert client.post("/api/auth/login", json={"identifier": email, "password": "Patient-Pass-1"}).status_code == 200


def test_staff_admins_demo_and_closed_accounts_cannot_use_google(client, google):
    email = f"doc.{uuid.uuid4().hex[:8]}@gmail.com"
    client.post("/api/auth/register", json={"role": "doctor", "full_name": "Dr Test", "email": email, "password": "Doctor-Pass-1"})
    res = _sign_in(client, token(email, sub="4001"))
    assert res.status_code == 403 and res.get_json()["error_code"] == "GOOGLE_SIGNIN_PATIENTS_ONLY"
    assert _sign_in(client, token("demo.patient@example.org", sub="4002")).status_code == 403
    closed = f"closed.{uuid.uuid4().hex[:8]}@gmail.com"
    uid = client.post("/api/auth/register", json={"role": "patient", "full_name": "Closed One", "email": closed, "password": "Patient-Pass-1"}).get_json()["user"]["id"]
    update_user(uid, {"is_active": False})
    res = _sign_in(client, token(closed, sub="4003"))
    assert res.status_code == 403 and res.get_json()["error_code"] == "ACCOUNT_INACTIVE"


@pytest.mark.parametrize(
    "credential, status, code",
    [
        (lambda: token(audience="someone-elses-app.apps.googleusercontent.com"), 401, "GOOGLE_TOKEN_INVALID"),
        (lambda: token(expires_in=-120), 401, "GOOGLE_TOKEN_INVALID"),
        (lambda: token(issuer="https://evil.example.org"), 401, "GOOGLE_TOKEN_INVALID"),
        (lambda: token()[:-12] + "AAAAAAAAAAAA", 401, "GOOGLE_TOKEN_INVALID"),  # signature changed
        (lambda: "not-a-token", 401, "GOOGLE_TOKEN_INVALID"),
        (lambda: token(verified=False), 403, "GOOGLE_EMAIL_NOT_VERIFIED"),
    ],
)
def test_tokens_google_did_not_make_for_smartcare_are_refused(client, google, credential, status, code):
    res = _sign_in(client, credential())
    assert res.status_code == status and res.get_json()["error_code"] == code
    assert "access_token" not in res.get_json()


def test_when_google_cannot_be_reached_the_person_is_told(client, monkeypatch):
    from google.auth.transport import requests as google_requests

    class Down:
        def __call__(self, url, **kwargs):
            raise ConnectionError("no network")

    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", CLIENT_ID)
    monkeypatch.setattr(google_requests, "Request", Down)
    res = _sign_in(client, token())
    assert res.status_code == 503 and res.get_json()["error_code"] == "GOOGLE_UNREACHABLE"


# --- SMARTCARE's own button: an access token, checked with Google's tokeninfo and userinfo --------------------
ACCESS_TOKEN = "ya29.a0-test-access-token-" + "x" * 40


class _GoogleAnswer:
    def __init__(self, status, body):
        self.status_code, self._body = status, body

    def json(self):
        return self._body


@pytest.fixture
def google_api(monkeypatch):
    """Google's tokeninfo and userinfo, as a dictionary the test can change. Every call is recorded."""
    seen = {"tokeninfo": (200, {"aud": CLIENT_ID, "azp": CLIENT_ID, "sub": "5001", "expires_in": "3599", "scope": "openid email profile"}),
            "userinfo": (200, {"sub": "5001", "email": "own.button@gmail.com", "email_verified": True, "name": "Kiran Shetty"}),
            "calls": []}

    def fake_get(url, timeout=None, params=None, headers=None):
        seen["calls"].append(url)
        if seen.get("down"):
            raise google_signin_service.requests.ConnectionError("no network")
        if url == google_signin_service.TOKENINFO_URL:
            assert params == {"access_token": ACCESS_TOKEN}
            return _GoogleAnswer(*seen["tokeninfo"])
        assert url == google_signin_service.USERINFO_URL and headers == {"Authorization": f"Bearer {ACCESS_TOKEN}"}
        return _GoogleAnswer(*seen["userinfo"])

    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", CLIENT_ID)
    monkeypatch.setattr(google_signin_service.requests, "get", fake_get)
    integration_health.reset()
    return seen


def _own_button(client, token=ACCESS_TOKEN):
    return client.post("/api/auth/google", json={"access_token": token})


def test_own_button_signs_in_with_the_account_google_confirms(client, google_api):
    google_api["userinfo"][1]["email"] = f"kiran.{uuid.uuid4().hex[:8]}@gmail.com"
    res = _own_button(client)
    body = res.get_json()
    assert res.status_code == 201 and body["new_account"] is True and body["user"]["full_name"] == "Kiran Shetty"
    assert google_api["calls"] == [google_signin_service.TOKENINFO_URL, google_signin_service.USERINFO_URL]
    again = _own_button(client)
    assert again.status_code == 200 and again.get_json()["user"]["id"] == body["user"]["id"]


@pytest.mark.parametrize(
    "change, status, code",
    [
        (lambda g: g.update(tokeninfo=(200, {**g["tokeninfo"][1], "aud": "another-app.apps.googleusercontent.com"})), 401, "GOOGLE_TOKEN_INVALID"),
        (lambda g: g.update(tokeninfo=(200, {**g["tokeninfo"][1], "expires_in": "0"})), 401, "GOOGLE_TOKEN_INVALID"),
        (lambda g: g.update(tokeninfo=(400, {"error_description": "Invalid Value"})), 401, "GOOGLE_TOKEN_INVALID"),
        (lambda g: g.update(userinfo=(200, {**g["userinfo"][1], "sub": "9999"})), 401, "GOOGLE_TOKEN_INVALID"),
        (lambda g: g.update(userinfo=(401, {})), 401, "GOOGLE_TOKEN_INVALID"),
        (lambda g: g.update(userinfo=(200, {**g["userinfo"][1], "email_verified": False})), 403, "GOOGLE_EMAIL_NOT_VERIFIED"),
        (lambda g: g.update(tokeninfo=(503, {})), 503, "GOOGLE_UNREACHABLE"),
        (lambda g: g.update(down=True), 503, "GOOGLE_UNREACHABLE"),
    ],
)
def test_own_button_tokens_google_does_not_confirm_for_smartcare_are_refused(client, google_api, change, status, code):
    change(google_api)
    res = _own_button(client)
    assert res.status_code == status and res.get_json()["error_code"] == code and "access_token" not in res.get_json()


def test_own_button_odd_tokens_never_reach_google(client, google_api):
    for token in ["short", "has spaces in it but is long enough", "<script>alert(1)</script>" * 3]:
        assert _own_button(client, token).status_code == 401
    assert google_api["calls"] == []
