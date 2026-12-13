import requests
import pytest

from app.config.settings import settings
from app.services.abdm_hfr_service import abdm_hfr_client


def _auth(client, email):
    res = client.post("/api/auth/login", json={"identifier": email, "password": "SmartCare@2026"})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.get_json()['access_token']}"}


def test_hfr_discovery_filters_and_profile_separation(client):
    # Search across seeded mock HFR hospitals with geo-distance calculation
    res = client.get("/api/hfr/hospitals/search?state=Karnataka&lat=12.9784&lng=77.6408&emergency_only=true")
    assert res.status_code == 200
    body = res.get_json()
    assert body["abdm_hfr_mode"] == "mock"
    assert body["mock_data_notice"] is not None
    assert len(body["hospitals"]) >= 3
    first = body["hospitals"][0]
    assert first["distance_km"] is not None
    assert first["registry_info"]["is_mock_data"] is True
    assert first["registry_info"]["source_label"].startswith("SIMULATED")
    assert first["smartcare_verified_data"]["is_verified"] is False
    samples = client.get("/api/hfr/hospitals/search?classification=SIMULATED&per_page=50").get_json()
    assert samples["classification_counts"]["simulated"] >= 6
    assert {f"hfr-hosp-{i}" for i in range(1, 7)}.issubset(
        {hospital["id"] for hospital in samples["hospitals"]}
    )
    assert all(hospital["record_classification"] == "SIMULATED" for hospital in samples["hospitals"])

    # Filter government hospitals in Delhi
    gov = client.get("/api/hfr/hospitals/search?state=Delhi&ownership=Government")
    assert gov.status_code == 200
    assert any("Sahasra Public Medical Centre" in h["name"] for h in gov.get_json()["hospitals"])

    # Detailed profile keeps HFR registry info separated from SMARTCARE treatments
    det = client.get(f"/api/hfr/hospitals/{first['id']}")
    assert det.status_code == 200
    detail = det.get_json()
    assert detail["hospital"]["hfr_facility_id"] is None
    assert len(detail["treatments"]) >= 1
    assert detail["treatments"][0]["data_source"] == "hospital_submitted"
    assert detail["emergency_services"]["emergency_24x7"] is True


def test_hfr_registration_dedup_verification_and_sync(client):
    h_hdr = _auth(client, "demo.hospital@example.org")
    a_hdr = _auth(client, "test.superadmin@example.org")

    # Register new hospital (must NOT be auto-verified)
    reg = client.post(
        "/api/hfr/hospitals/register",
        headers=h_hdr,
        json={
            "name": "Sunrise Cardiac & Trauma Institute",
            "hfr_facility_id": "IN2910009999",
            "facility_type": "Multi-Specialty Hospital",
            "ownership_type": "Private",
            "address": "14 Residency Road",
            "state": "Karnataka",
            "city": "Bengaluru",
            "pincode": "560025",
            "phone": "+91-80-4555-9900",
            "specialties": ["Cardiology", "Critical Care"],
            "emergency_24x7": True,
            "icu_beds_total": 16,
            "icu_beds_available": 5,
        },
    )
    assert reg.status_code == 201
    new_id = reg.get_json()["hospital_id"]
    assert reg.get_json()["verification_status"] == "pending_review"

    # Duplicate HFR Facility ID must be blocked (409)
    dup = client.post(
        "/api/hfr/hospitals/register",
        headers=h_hdr,
        json={
            "name": "Duplicate Test Hospital",
            "hfr_facility_id": "IN2910009999",
            "state": "Karnataka",
            "city": "Bengaluru",
            "pincode": "560025",
        },
    )
    assert dup.status_code == 409

    # Hospital Admin updates departments, treatments, doctors & emergency beds
    upd = client.put(
        f"/api/hfr/hospitals/{new_id}",
        headers=h_hdr,
        json={
            "add_department": {"name": "Cardiac ICU", "head_doctor_name": "Dr. Rao", "is_24x7": True},
            "add_treatment": {
                "disease_name": "Coronary Artery Disease",
                "treatment_name": "Coronary Angiogram",
                "estimated_min_cost_inr": 15000,
                "estimated_max_cost_inr": 25000,
            },
            "add_doctor": {"full_name": "Dr. Meera S", "medical_registration_number": "KMC-88121", "specialty": "Cardiology"},
        },
    )
    assert upd.status_code == 200

    # Super Admin reviews and verifies the facility
    ver = client.post(
        f"/api/hfr/hospitals/{new_id}/verify",
        headers=a_hdr,
        json={
            "decision": "verified",
            "review_notes": "Registration verified",
            "evidence_reference": "https://hospital.example/registry/sunrise",
        },
    )
    assert ver.status_code == 200
    assert ver.get_json()["verification_status"] == "verified"

    # Trigger mock ABDM HFR sync and verify sync log creation
    sync_res = client.post("/api/hfr/sync", headers=a_hdr, json={"state": "Telangana"})
    assert sync_res.status_code == 200
    assert sync_res.get_json()["is_mock_data"] is True
    assert sync_res.get_json()["synced_count"] >= 1

    logs = client.get("/api/hfr/sync-logs", headers=a_hdr)
    assert logs.status_code == 200
    assert len(logs.get_json()["logs"]) >= 1

    # Verify /api/hfr/status & /api/hfr/connection/test never falsely claim live integration without credentials
    st = client.get("/api/hfr/status")
    assert st.status_code == 200
    assert st.get_json()["live_verified"] is False
    assert st.get_json()["connection_state"] == "DEVELOPMENT_MOCK"
    assert "credentials" in st.get_json()["explanation"].lower()
    assert len(st.get_json()["onboarding_requirements"]) >= 3

    conn_test = client.post("/api/hfr/connection/test", headers=a_hdr, json={})
    assert conn_test.status_code == 200
    assert conn_test.get_json()["live_verified"] is False

    # Verify exclude_simulated=true separates real hospital-submitted records from simulated samples
    genuine = client.get("/api/hfr/hospitals/search?exclude_simulated=true")
    assert genuine.status_code == 200
    g_list = genuine.get_json()["hospitals"]
    assert all(h["record_classification"] != "SIMULATED" for h in g_list)
    assert any(h["id"] == new_id and h["record_classification"] == "VERIFIED" for h in g_list)


def test_hfr_connection_test_uses_real_facility_id_and_current_sandbox_endpoints(client, monkeypatch):
    monkeypatch.setattr(settings, "ABDM_HFR_MODE", "sandbox")
    monkeypatch.setattr(settings, "ABDM_CLIENT_ID", "test-client-id")
    monkeypatch.setattr(settings, "ABDM_CLIENT_SECRET", "test-client-secret")
    monkeypatch.setattr(settings, "ABDM_GATEWAY_BASE_URL", "https://dev.abdm.gov.in")
    monkeypatch.setattr(settings, "ABDM_SESSION_PATH", "/api/hiecm/gateway/v3/sessions")
    monkeypatch.setattr(settings, "ABDM_HFR_BASE_URL", "https://apihspsbx.abdm.gov.in/v4/int")
    monkeypatch.setattr(settings, "ABDM_HFR_SEARCH_PATH", "/FacilityManagement/v1.5/facility/search")
    abdm_hfr_client._token = None

    requests_seen = []

    class Response:
        def __init__(self, status_code, body):
            self.status_code = status_code
            self._body = body

        def raise_for_status(self):
            if self.status_code >= 400:
                raise requests.HTTPError(response=self)

        def json(self):
            return self._body

    def fake_post(url, *, json, headers, timeout):
        requests_seen.append((url, json, headers, timeout))
        if url.endswith("/api/hiecm/gateway/v3/sessions"):
            return Response(202, {"accessToken": "sandbox-access-token", "expiresIn": 1200})
        return Response(200, {"facilities": [], "totalFacilities": 0, "numberOfPages": 0})

    monkeypatch.setattr("app.services.abdm_hfr_service.requests.post", fake_post)
    auth = _auth(client, "test.superadmin@example.org")
    res = client.post(
        "/api/hfr/connection/test",
        headers=auth,
        json={"sample_facility_id": "IN2910000101"},
    )

    assert res.status_code == 200
    assert res.get_json()["connection_state"] == "LIVE_VERIFIED"
    assert requests_seen[0][0] == "https://dev.abdm.gov.in/api/hiecm/gateway/v3/sessions"
    assert requests_seen[0][1] == {
        "clientId": "test-client-id",
        "clientSecret": "test-client-secret",
        "grantType": "client_credentials",
    }
    assert requests_seen[1][0] == (
        "https://apihspsbx.abdm.gov.in/v4/int/FacilityManagement/v1.5/facility/search"
    )
    assert requests_seen[1][1]["facilityId"] == "IN2910000101"
    assert requests_seen[1][1]["resultsPerPage"] == 10
    assert "sandbox-access-token" not in res.get_data(as_text=True)
    assert "test-client-secret" not in res.get_data(as_text=True)


def test_hfr_connection_errors_never_return_or_log_exception_secrets(client, monkeypatch):
    monkeypatch.setattr(settings, "ABDM_HFR_MODE", "sandbox")
    monkeypatch.setattr(settings, "ABDM_CLIENT_ID", "test-client-id")
    monkeypatch.setattr(settings, "ABDM_CLIENT_SECRET", "test-client-secret")
    monkeypatch.setattr(settings, "ABDM_GATEWAY_BASE_URL", "https://dev.abdm.gov.in")
    abdm_hfr_client._token = None

    def fail_with_sensitive_text(*_args, **_kwargs):
        raise RuntimeError("upstream echoed test-client-secret")

    monkeypatch.setattr("app.services.abdm_hfr_service.requests.post", fail_with_sensitive_text)
    auth = _auth(client, "test.superadmin@example.org")
    res = client.post(
        "/api/hfr/connection/test",
        headers=auth,
        json={"sample_facility_id": "IN2910000101"},
    )

    assert res.status_code == 503
    assert res.get_json()["connection_state"] == "UNAVAILABLE"
    assert res.get_json()["error_code"] == "REQUEST_FAILED"
    assert "test-client-secret" not in res.get_data(as_text=True)
    status = client.get("/api/hfr/status")
    assert "test-client-secret" not in status.get_data(as_text=True)
    logs = client.get("/api/hfr/sync-logs", headers=auth)
    assert "test-client-secret" not in logs.get_data(as_text=True)


def test_hfr_connection_test_requires_admin_auth(client):
    res = client.post("/api/hfr/connection/test", json={"sample_facility_id": "IN2910000101"})
    assert res.status_code == 401


def test_hfr_live_sync_requires_real_search_filters(client, monkeypatch):
    monkeypatch.setattr(settings, "ABDM_HFR_MODE", "sandbox")
    monkeypatch.setattr(settings, "ABDM_CLIENT_ID", "test-client-id")
    monkeypatch.setattr(settings, "ABDM_CLIENT_SECRET", "test-client-secret")
    monkeypatch.setattr("app.services.abdm_hfr_service.requests.post", lambda *_args, **_kwargs: pytest.fail("unexpected API call"))
    auth = _auth(client, "test.superadmin@example.org")
    res = client.post("/api/hfr/sync", headers=auth, json={"state": "Karnataka"})

    assert res.status_code == 422
    assert res.get_json()["error_code"] == "SEARCH_FILTERS_REQUIRED"


def test_hfr_live_sync_resolves_state_names_to_lgd_codes(client, monkeypatch):
    monkeypatch.setattr(settings, "ABDM_HFR_MODE", "sandbox")
    monkeypatch.setattr(settings, "ABDM_CLIENT_ID", "test-client-id")
    monkeypatch.setattr(settings, "ABDM_CLIENT_SECRET", "test-client-secret")
    monkeypatch.setattr(settings, "ABDM_GATEWAY_BASE_URL", "https://dev.abdm.gov.in")
    monkeypatch.setattr(settings, "ABDM_SESSION_PATH", "/api/hiecm/gateway/v3/sessions")
    monkeypatch.setattr(settings, "ABDM_HFR_BASE_URL", "https://apihspsbx.abdm.gov.in/v4/int")
    monkeypatch.setattr(settings, "ABDM_HFR_SEARCH_PATH", "/FacilityManagement/v1.5/facility/search")
    abdm_hfr_client._token = None

    requests_seen = []

    class Response:
        status_code = 200

        def __init__(self, body):
            self.body = body

        def raise_for_status(self):
            return None

        def json(self):
            return self.body

    def fake_post(url, *, json, **_kwargs):
        requests_seen.append((url, json))
        if url.endswith("/api/hiecm/gateway/v3/sessions"):
            return Response({"accessToken": "sandbox-access-token", "expiresIn": 1200})
        return Response({"facilities": [], "totalFacilities": 0, "numberOfPages": 0})

    monkeypatch.setattr("app.services.abdm_hfr_service.requests.post", fake_post)
    auth = _auth(client, "test.superadmin@example.org")
    res = client.post(
        "/api/hfr/sync",
        headers=auth,
        json={"state": "Karnataka", "facility_name": "test hospital"},
    )

    assert res.status_code == 200
    assert res.get_json()["status"] == "success"
    assert requests_seen[1][1]["stateLGDCode"] == "29"
    assert requests_seen[1][1]["facilityName"] == "test hospital"
