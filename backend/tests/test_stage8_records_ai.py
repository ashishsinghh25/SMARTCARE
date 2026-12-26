"""Stage 8: file storage, consent, access history, the health assistant, report checks and the status list.

Uses the throw-away test database (conftest.py). All people, reports and laboratories are fictional.
Outside services are replaced by small stand-ins; nothing here goes to the internet.
"""
import io
import threading
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.config.settings import settings
from app.services import ai_service, integration_health, integration_status, object_storage, ocr_service
from app.services.firebase_service import firebase_gw
from app.services.object_storage import StorageError
from app.services.report_parser import parse_report
from conftest import TEST_PASSWORD, TEST_SUPER_ADMIN_EMAIL

PATIENT, DOCTOR, HOSPITAL = "demo.patient@example.org", "demo.doctor@example.org", "demo.hospital@example.org"
REPORT = """CITY TEST LABORATORY
Patient name: FICTIONAL PERSON    Age: 40
Report date: 03/11/2026
Hemoglobin          10.5   g/dL     12.0 - 16.0
WBC                 6500   /cumm    4000 - 11000
HbA1c               6.9    %        4.0 - 5.6
Creatinine          0.9    mg/dL
"""


def _hdr(client, identifier, password=TEST_PASSWORD):
    res = client.post("/api/auth/login", json={"identifier": identifier, "password": password})
    assert res.status_code == 200, res.get_json()
    return {"Authorization": f"Bearer {res.get_json()['access_token']}"}


def _register(client, role="patient", **extra):
    body = {"role": role, "full_name": f"Stage8 {role}", "email": f"s8-{uuid.uuid4().hex[:10]}@example.org", "password": "Stage8-Password-1", **extra}
    res = client.post("/api/auth/register", json=body)
    assert res.status_code == 201, res.get_json()
    return res.get_json()["user"]["id"], {"Authorization": f"Bearer {res.get_json()['access_token']}"}


def _upload(client, hdr, text=REPORT, name="report.txt", **fields):
    res = client.post("/api/records/upload", headers=hdr, data={"file": (io.BytesIO(text.encode()), name), "title": "Blood test", **fields}, content_type="multipart/form-data")
    return res


def _record(client, hdr, **kw):
    res = _upload(client, hdr, **kw)
    assert res.status_code == 201, res.get_json()
    return res.get_json()["record"]


# ---------------------------------------------------------------------------------------------
# File storage
# ---------------------------------------------------------------------------------------------


class _FakeS3(BaseHTTPRequestHandler):
    """Just enough of S3 for save, read and delete. Files are kept in memory."""

    protocol_version = "HTTP/1.1"
    files: dict = {}
    refuse = False

    def _send(self, status, body=b""):
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _refused(self):
        if not self.refuse:
            return False
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self._send(403, b"<Error><Code>AccessDenied</Code></Error>")
        return True

    def do_PUT(self):
        if not self._refused():
            self.files[self.path] = self.rfile.read(int(self.headers["Content-Length"]))
            self._send(200)

    def do_GET(self):
        if self._refused():
            return
        body = self.files.get(self.path)
        self._send(200, body) if body is not None else self._send(404, b"<Error><Code>NoSuchKey</Code></Error>")

    def do_DELETE(self):
        if not self._refused():
            self.files.pop(self.path, None)
            self._send(204)

    def log_message(self, *args):
        pass


@pytest.fixture
def s3(monkeypatch):
    _FakeS3.files, _FakeS3.refuse = {}, False
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeS3)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for name, value in {
        "STORAGE_BACKEND": "s3",
        "S3_ENDPOINT_URL": f"http://127.0.0.1:{server.server_port}",
        "S3_REGION": "auto",
        "S3_BUCKET": "test-bucket",
        "S3_PREFIX": "vault",
        "S3_ACCESS_KEY_ID": "test-id",
        "S3_SECRET_ACCESS_KEY": "test-secret",
    }.items():
        monkeypatch.setattr(settings, name, value)
    object_storage.reset_storage()
    yield _FakeS3
    object_storage.reset_storage()
    server.shutdown()
    server.server_close()


def test_files_go_to_s3_encrypted_and_come_back(client, s3):
    hdr = _hdr(client, PATIENT)
    record = _record(client, hdr)
    assert "storage_key" not in record and "checksum_sha256" not in record
    (path, stored), = s3.files.items()
    assert path.startswith("/test-bucket/vault/rec-")
    assert b"Hemoglobin" not in stored and b"FICTIONAL" not in stored  # the provider only sees encrypted data
    assert client.get(f"/api/records/{record['id']}/download", headers=hdr).data == REPORT.encode()
    assert client.delete(f"/api/records/{record['id']}", headers=hdr).status_code == 200
    assert s3.files == {}


def test_a_storage_failure_is_reported_and_leaves_no_record(client, s3):
    hdr = _hdr(client, PATIENT)
    record = _record(client, hdr)
    before = len(client.get("/api/records", headers=hdr).get_json()["records"])
    s3.refuse = True
    failed = _upload(client, hdr)
    assert failed.status_code == 502 and failed.get_json()["error_code"] == "STORAGE_ERROR"
    assert "test-secret" not in failed.get_data(as_text=True)
    assert client.get(f"/api/records/{record['id']}/download", headers=hdr).status_code == 502
    # The file could not be deleted, so the record stays. Otherwise the file would be forgotten.
    assert client.delete(f"/api/records/{record['id']}", headers=hdr).status_code == 502
    assert len(client.get("/api/records", headers=hdr).get_json()["records"]) == before
    s3.refuse = False
    assert client.delete(f"/api/records/{record['id']}", headers=hdr).status_code == 200


def test_no_file_is_accepted_when_it_would_be_lost(client, monkeypatch):
    """In production the local folder is refused: Render's free disk is emptied at every restart."""
    hdr = _hdr(client, PATIENT)
    monkeypatch.setattr(settings, "IS_PRODUCTION", True)
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "local")
    monkeypatch.setattr(settings, "ALLOW_LOCAL_FILES_IN_PRODUCTION", False)
    refused = _upload(client, hdr)
    assert refused.status_code == 503 and refused.get_json()["error_code"] == "STORAGE_NOT_CONFIGURED"
    monkeypatch.setattr(settings, "ALLOW_LOCAL_FILES_IN_PRODUCTION", True)
    assert _upload(client, hdr).status_code == 201


def test_vault_key_is_separate_and_old_files_still_open(client, monkeypatch):
    hdr = _hdr(client, PATIENT)
    monkeypatch.setattr(settings, "VAULT_ENCRYPTION_KEY", "")
    old = _record(client, hdr)  # stored before a separate key existed
    monkeypatch.setattr(settings, "VAULT_ENCRYPTION_KEY", "first-separate-vault-key-for-tests-0001")
    new = _record(client, hdr)
    for record in (old, new):
        assert client.get(f"/api/records/{record['id']}/download", headers=hdr).data == REPORT.encode()
    monkeypatch.setattr(settings, "VAULT_ENCRYPTION_KEY", "another-separate-vault-key-for-tests-02")
    assert client.get(f"/api/records/{old['id']}/download", headers=hdr).status_code == 200
    wrong = client.get(f"/api/records/{new['id']}/download", headers=hdr)
    assert wrong.status_code == 502 and b"Hemoglobin" not in wrong.data


def test_storage_keys_cannot_leave_the_folder():
    with pytest.raises(StorageError):
        object_storage.LocalStorage().get("..")
    assert object_storage.LocalStorage()._path("../../secret.txt").endswith("secret.txt")
    assert ".." not in object_storage.LocalStorage()._path("../../secret.txt").replace(settings.LOCAL_VAULT_PATH, "")


# ---------------------------------------------------------------------------------------------
# Consent and access history
# ---------------------------------------------------------------------------------------------


def test_sharing_again_changes_one_consent_and_revoking_ends_it(client):
    patient, doctor = _hdr(client, PATIENT), _hdr(client, DOCTOR)
    rid = _record(client, patient)["id"]
    url = f"/api/records/{rid}/share"
    assert client.get(f"/api/records/{rid}/download", headers=doctor).status_code == 403

    first = client.post(url, headers=patient, json={"grantee_user_id": "user-doctor-1", "grantee_name": "Somebody Else", "days": 7}).get_json()["consent"]
    again = client.post(url, headers=patient, json={"grantee_user_id": "user-doctor-1", "days": 30}).get_json()["consent"]
    assert first["id"] == again["id"] and again["expires_at"] > first["expires_at"]
    assert first["grantee_name"] != "Somebody Else"  # the name comes from the account
    for bad in (0, 366, "7", True, 1.5):
        assert client.post(url, headers=patient, json={"grantee_user_id": "user-doctor-1", "days": bad}).status_code == 422

    assert client.get(f"/api/records/{rid}/download", headers=doctor).data == REPORT.encode()
    shared = next(r for r in client.get("/api/records/shared-with-me", headers=doctor).get_json()["records"] if r["record_id"] == rid)
    assert shared["expires_at"] and "ocr_text_preview" not in shared and "storage_key" not in shared

    assert client.patch(f"/api/records/consents/{first['id']}/revoke", headers=doctor).status_code in {403, 404}
    assert client.patch(f"/api/records/consents/{first['id']}/revoke", headers=patient).status_code == 200
    assert client.get(f"/api/records/{rid}/download", headers=doctor).status_code == 403
    mine = next(c for c in client.get("/api/records/consents", headers=patient).get_json()["consents"] if c["id"] == first["id"])
    assert mine["status"] == "revoked" and mine["record_title"] == "Blood test"


def test_a_consent_ends_by_itself(client):
    patient, doctor = _hdr(client, PATIENT), _hdr(client, DOCTOR)
    rid = _record(client, patient)["id"]
    consent = client.post(f"/api/records/{rid}/share", headers=patient, json={"grantee_user_id": "user-doctor-1", "days": 1}).get_json()["consent"]
    assert client.get(f"/api/records/{rid}/download", headers=doctor).status_code == 200
    yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    firebase_gw.store.set_doc("consent_records", consent["id"], {"expires_at": yesterday}, merge=True)
    assert client.get(f"/api/records/{rid}/download", headers=doctor).status_code == 403
    assert rid not in [r["record_id"] for r in client.get("/api/records/shared-with-me", headers=doctor).get_json()["records"]]
    mine = next(c for c in client.get("/api/records/consents", headers=patient).get_json()["consents"] if c["id"] == consent["id"])
    assert mine["status"] == "expired"


def test_patient_sees_who_opened_a_record(client):
    patient, doctor = _hdr(client, PATIENT), _hdr(client, DOCTOR)
    rid = _record(client, patient, title="History check")["id"]
    client.post(f"/api/records/{rid}/share", headers=patient, json={"grantee_user_id": "user-doctor-1"})
    client.get(f"/api/records/{rid}/download", headers=doctor)
    entries = [e for e in client.get("/api/records/access-log", headers=patient).get_json()["entries"] if e["record_title"] == "History check"]
    assert [e["action"] for e in entries] == ["opened", "shared", "added"]
    assert entries[0]["by"] != "You" and entries[1]["by"] == entries[2]["by"] == "You"
    notes = client.get("/api/notifications", headers=patient).get_json()["notifications"]
    assert any(n["title"] == "A health record was opened" for n in notes)

    # Deleting ends every consent. The history stays, also who opened it before.
    assert client.delete(f"/api/records/{rid}", headers=patient).status_code == 200
    assert client.get(f"/api/records/{rid}/download", headers=doctor).status_code == 404
    consents = [c for c in client.get("/api/records/consents", headers=patient).get_json()["consents"] if c["record_id"] == rid]
    assert [c["status"] for c in consents] == ["revoked"] and consents[0]["record_title"] == "History check"
    after = client.get("/api/records/access-log", headers=patient).get_json()["entries"]
    assert after[0]["action"] == "deleted"
    # Another patient sees nothing of this.
    _, other = _register(client)
    assert client.get("/api/records/access-log", headers=other).get_json()["entries"] == []
    assert client.get("/api/records/consents", headers=other).get_json()["consents"] == []
    for path in ("consents", "access-log", "recipients"):
        assert client.get(f"/api/records/{path}", headers=doctor).status_code == 403


def test_pharmacy_opening_a_prescription_file_is_in_the_history(client):
    patient, pharmacy = _hdr(client, PATIENT), _hdr(client, "demo.pharmacy@example.org")
    rid = _record(client, patient, title="Uploaded prescription", category="prescription")["id"]
    order = client.post("/api/pharmacies/orders", headers=patient, json={"pharmacy_id": "pharm-1", "items": [{"medicine_id": "pmed-demo-6", "quantity": 1}], "record_id": rid, "share_prescription": True})
    assert order.status_code == 201, order.get_json()
    assert client.get(f"/api/pharmacy-admin/orders/{order.get_json()['order']['id']}/prescription/file", headers=pharmacy).status_code == 200
    entries = [e for e in client.get("/api/records/access-log", headers=patient).get_json()["entries"] if e["record_title"] == "Uploaded prescription"]
    assert entries[0]["action"] == "opened" and entries[0]["by"] != "You"


def test_recipients_are_bookable_doctors_only(client):
    demo = client.get("/api/records/recipients", headers=_hdr(client, PATIENT)).get_json()["recipients"]
    assert "user-doctor-1" in [r["user_id"] for r in demo]
    assert all(set(r) == {"user_id", "name", "speciality", "hospital_name", "my_doctor", "is_simulated"} for r in demo)
    # A demo account has a public password, so it is never offered to a non-demo patient.
    _, real = _register(client)
    assert "user-doctor-1" not in [r["user_id"] for r in client.get("/api/records/recipients", headers=real).get_json()["recipients"]]


# ---------------------------------------------------------------------------------------------
# Reading reports
# ---------------------------------------------------------------------------------------------


def test_values_are_compared_only_with_the_range_in_the_report():
    read = parse_report(REPORT)
    found = {p["test_name"]: p for p in read["parameters"]}
    assert read["laboratory"] == "CITY TEST LABORATORY" and read["report_date"] == "2026-11-03"
    assert (found["Hemoglobin"]["extracted_value"], found["Hemoglobin"]["unit"], found["Hemoglobin"]["flagged_result"]) == (10.5, "g/dL", "LOW")
    assert found["White blood cells (WBC)"]["flagged_result"] == "NORMAL"
    assert found["HbA1c"]["flagged_result"] == "HIGH"
    assert found["Creatinine"]["reference_range"] is None and found["Creatinine"]["flagged_result"] == "NOT_COMPARED"
    assert len(found) == 4  # name, age and date are not results


@pytest.mark.parametrize(
    "line,value,unit,flag",
    [
        ("Hemoglobin: 13.2", 13.2, None, "NOT_COMPARED"),  # no unit is added
        ("Platelet Count 1,50,000 /cumm 1,50,000 - 4,50,000", 150000, "/cumm", "NORMAL"),
        ("Total Cholesterol 210 mg/dL < 200", 210, "mg/dL", "HIGH"),
        ("HDL Cholesterol 38 mg/dL > 40", 38, "mg/dL", "LOW"),
        ("Serum Creatinine 1.5 H mg/dL 0.6 - 1.2", 1.5, "mg/dL", "HIGH"),
        ("ESR 20 mm/hr up to 20", 20, "mm/hr", "NORMAL"),
        ("TSH 5.0 uIU/mL 5.0 - 0.4", 5.0, "uIU/mL", "NOT_COMPARED"),  # a misread range is not used
    ],
)
def test_single_lines(line, value, unit, flag):
    (item,) = parse_report(line)["parameters"]
    assert (item["extracted_value"], item["unit"], item["flagged_result"]) == (value, unit, flag)


@pytest.mark.parametrize("line", ["Blood pressure 120/80", "TSH < 0.01 uIU/mL 0.4 - 4.0", "Hemoglobin 12.0 - 16.0", "Phone 080 1234 5678", "Age 40", "Report date 03/11/2026", "Hemoglobin"])
def test_lines_that_are_not_a_clear_result_are_left_out(line):
    assert parse_report(line)["parameters"] == []


def test_report_check_is_saved_downloaded_and_deleted_by_its_owner(client):
    patient = _hdr(client, PATIENT)
    rid = _record(client, patient)["id"]
    res = client.post("/api/ai/report/analyze", headers=patient, json={"record_id": rid})
    assert res.status_code == 200, res.get_json()
    check = res.get_json()["analysis"]
    assert check["comparison"] == {"outside": 2, "within": 1, "not_compared": 1}
    assert check["explanation_source"] == "built_in_guide" and check["record_id"] == rid and check["report_date"] == "2026-11-03"
    pdf = client.get(f"/api/ai/reports/{check['id']}/download", headers=patient)
    assert pdf.status_code == 200 and pdf.data.startswith(b"%PDF") and pdf.headers["Content-Disposition"].startswith("attachment;")
    text = ocr_service.extract_text(pdf.data, "check.pdf").text
    assert "Hemoglobin" in text and "Below the range" in text and "not a diagnosis" in text
    assert "FICTIONAL" not in text  # the person's name is not copied into the result

    _, other = _register(client)
    assert client.get("/api/ai/reports", headers=other).get_json()["analyses"] == []
    for call in (client.get(f"/api/ai/reports/{check['id']}/download", headers=other), client.delete(f"/api/ai/reports/{check['id']}", headers=other)):
        assert call.status_code == 404
    assert client.post("/api/ai/report/analyze", headers=other, json={"record_id": rid}).status_code == 404
    assert client.delete(f"/api/ai/reports/{check['id']}", headers=patient).status_code == 200
    assert check["id"] not in [a["id"] for a in client.get("/api/ai/reports", headers=patient).get_json()["analyses"]]


def test_a_photo_without_ocr_is_refused_honestly(client, monkeypatch):
    monkeypatch.setattr(ocr_service, "tesseract_path", lambda: None)
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 40
    res = client.post("/api/ai/report/analyze", headers=_hdr(client, PATIENT), data={"file": (io.BytesIO(png), "photo.png")}, content_type="multipart/form-data")
    assert res.status_code == 422 and "not set up" in res.get_json()["error"]
    nothing = client.post("/api/ai/report/analyze", headers=_hdr(client, PATIENT), json={"report_text": "Only words here"})
    assert nothing.status_code == 200 and nothing.get_json()["analysis"]["extracted_parameters"] == []


def test_values_from_a_photo_are_marked_uncertain(client, monkeypatch):
    blurry = ocr_service.ExtractedText("Hemoglobin 10.5 g/dL 12.0 - 16.0", ocr_service.PHOTO_OCR, confidence=55)
    monkeypatch.setattr("app.routes.ai_routes.extract_text", lambda raw, name: blurry)
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 40
    res = client.post("/api/ai/report/analyze", headers=_hdr(client, PATIENT), data={"file": (io.BytesIO(png), "photo.png")}, content_type="multipart/form-data")
    check = res.get_json()["analysis"]
    assert "hard to read" in check["reading_note"] and check["extracted_parameters"][0]["extraction_confidence"] == "uncertain"


def test_older_checks_do_not_show_ranges_the_report_never_had(client):
    firebase_gw.store.set_doc(
        "report_analyses",
        "ana-old-test",
        {"id": "ana-old-test", "patient_user_id": "user-patient-1", "extracted_parameters": [{"test_name": "Hemoglobin", "extracted_value": 10, "unit": "g/dL", "reference_range": "12-16", "flagged_result": "LOW"}], "ai_explanation": "old"},
    )
    shown = next(a for a in client.get("/api/ai/reports", headers=_hdr(client, PATIENT)).get_json()["analyses"] if a["id"] == "ana-old-test")
    assert shown["extracted_parameters"][0]["flagged_result"] == "NOT_COMPARED" and shown["extracted_parameters"][0]["reference_range"] is None
    assert firebase_gw.store.get_doc("report_analyses", "ana-old-test")["ai_explanation"] == "old"  # stored data is untouched


# ---------------------------------------------------------------------------------------------
# Assistant
# ---------------------------------------------------------------------------------------------


def _ask(client, message, language="en"):
    res = client.post("/api/ai/chat", headers=_hdr(client, PATIENT), json={"message": message, "language": language})
    assert res.status_code == 200, res.get_json()
    return res.get_json()


@pytest.mark.parametrize("text", ["I have chest pain", "my father can’t breathe", "He is unconscious", "snake bite on the leg", "left side is numb", "मेरे सीने में दर्द है", "ಎದೆ ನೋವು"])
def test_red_flags_always_come_first(client, monkeypatch, text):
    monkeypatch.setattr(ai_service, "_generate", lambda prompt: pytest.fail("an emergency must never wait for an AI model"))
    reply = _ask(client, text)
    assert reply["emergency_escalation"] is True and reply["call_number"] == "112" and "112" in reply["reply"]


def test_a_person_in_crisis_gets_the_helpline(client):
    reply = _ask(client, "I want to end my life")
    assert reply["emergency_kind"] == "crisis" and reply["call_number"] == "14416" and "14416" in reply["reply"]


def test_guide_answers_are_labelled_and_honest(client):
    fever = _ask(client, "I have fever since yesterday")
    assert fever["source"] == "built_in_guide" and fever["matched"] and fever["title"] == "Fever" and fever["points"]
    meaning = _ask(client, "What does creatinine mean?")
    assert "Creatinine" in meaning["title"] and "range printed on your own report" in " ".join(meaning["points"])
    unknown = _ask(client, "Tell me about quantum computers")
    assert unknown["matched"] is False and "no text" in unknown["title"]
    hindi = _ask(client, "knee pain", "hi")
    assert hindi["language"] == "en" and "Hindi" in hindi["language_note"]
    info = client.get("/api/ai/info", headers=_hdr(client, PATIENT)).get_json()
    assert info["gemini_configured"] is False and "nothing is sent" in info["privacy_note"]


class _FakeGemini:
    """Stands in for the Gemini client; `prompts` shows exactly what would leave the server."""

    def __init__(self, result):
        self.result, self.prompts, self.models = result, [], self

    # Like google-genai's Client: used in a "with" block, which closes it afterwards.
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def generate_content(self, *, model, contents, config):
        self.prompts.append(contents)
        if isinstance(self.result, Exception):
            raise self.result
        return type("Answer", (), {"text": self.result})()


@pytest.fixture
def gemini(monkeypatch):
    def use(result):
        fake = _FakeGemini(result)
        monkeypatch.setattr(settings, "AI_PROVIDER", "gemini")
        monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key-never-shown")
        monkeypatch.setattr(ai_service, "_client", lambda: fake)
        # A new stand-in is a new situation at Google: answers remembered from the last one do not count.
        monkeypatch.setattr(ai_service, "_answers", ai_service.OrderedDict())
        return fake

    integration_health.reset()
    yield use
    integration_health.reset()


def test_gemini_answer_is_labelled_and_failure_falls_back(client, gemini):
    gemini("Rest and drink water.")
    good = _ask(client, "I have fever")
    assert good["source"] == "gemini" and good["reply"] == "Rest and drink water." and good["data_classification"] != "SIMULATED_DEMO"
    gemini(RuntimeError("quota exceeded for key test-key-never-shown"))
    fallback = _ask(client, "I have fever")
    assert fallback["source"] == "built_in_guide" and fallback["title"] == "Fever"
    seen = integration_health.last("ai")
    assert seen["ok"] is False and "test-key" not in seen["detail"]


def test_report_goes_to_gemini_only_on_request_and_without_the_person(client, gemini):
    fake, patient = gemini("Hemoglobin carries oxygen."), _hdr(client, PATIENT)
    plain = client.post("/api/ai/report/analyze", headers=patient, json={"report_text": REPORT}).get_json()["analysis"]
    assert fake.prompts == [] and plain["explanation_source"] == "built_in_guide"
    asked = client.post("/api/ai/report/analyze", headers=patient, json={"report_text": REPORT, "use_ai": True}).get_json()["analysis"]
    assert asked["explanation_source"] == "gemini" and asked["ai_explanation"] == "Hemoglobin carries oxygen."
    (prompt,) = fake.prompts
    assert "Hemoglobin: 10.5" in prompt
    for private in ("FICTIONAL", "CITY TEST", "2026", "40"):
        assert private not in prompt.replace("4000", "")


# ---------------------------------------------------------------------------------------------
# What is connected
# ---------------------------------------------------------------------------------------------


@pytest.fixture
def checks(monkeypatch):
    """No real calls: each test decides what the last call to a service returned."""
    integration_status.reset_checks()
    monkeypatch.setattr(integration_status, "_checks", lambda: [])
    yield
    integration_status.reset_checks()


def _status(client, key):
    return next(i for i in client.get("/api/system/integrations").get_json()["integrations"] if i["key"] == key)


def test_a_key_alone_never_means_live(client, checks, monkeypatch):
    assert _status(client, "ai")["status"] == "NOT_CONFIGURED"
    monkeypatch.setattr(settings, "AI_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key-never-shown")
    assert _status(client, "ai")["status"] == "ERROR"  # it has not answered yet
    integration_health.record("ai", True)
    assert _status(client, "ai")["status"] == "LIVE" and _status(client, "ai")["last_success_at"]
    integration_health.record("ai", False, "Gemini did not answer (ClientError, code 429)")
    failed = _status(client, "ai")
    assert failed["status"] == "ERROR" and "429" in failed["details"] and failed["last_success_at"]
    assert "test-key" not in client.get("/api/system/integrations").get_data(as_text=True)


def test_status_list_uses_only_the_four_words(client, checks, monkeypatch):
    items = {i["key"]: i["status"] for i in client.get("/api/system/integrations").get_json()["integrations"]}
    assert set(items.values()) <= {"LIVE", "DEMO", "NOT_CONFIGURED", "ERROR"}
    assert set(items) == {"database", "ai", "ocr", "maps", "map_search", "routing", "gps", "payments", "abha", "hfr", "video", "notifications", "email", "google_signin", "messaging", "firebase", "storage"}
    assert (items["database"], items["payments"], items["storage"], items["email"], items["messaging"], items["abha"]) == ("LIVE", "DEMO", "NOT_CONFIGURED", "NOT_CONFIGURED", "NOT_CONFIGURED", "DEMO")
    monkeypatch.setattr(settings, "PAYMENT_MODE", "live")
    monkeypatch.setattr(settings, "RAZORPAY_KEY_ID", "")
    assert _status(client, "payments")["status"] == "NOT_CONFIGURED"


def test_storage_is_live_only_after_a_real_round_trip(client, s3, checks):
    assert _status(client, "storage")["status"] == "ERROR"
    integration_status._check_storage()
    assert _status(client, "storage")["status"] == "LIVE" and s3.files == {}
    s3.refuse = True
    integration_status._check_storage()
    assert _status(client, "storage")["status"] == "ERROR"


def test_only_the_super_admin_can_start_the_checks(client, checks):
    url = "/api/system/integrations/check"
    assert client.post(url).status_code == 401
    assert client.post(url, headers=_hdr(client, HOSPITAL)).status_code == 403
    assert client.post(url, headers=_hdr(client, TEST_SUPER_ADMIN_EMAIL)).status_code == 200


def test_map_errors_do_not_reveal_what_was_searched(client, monkeypatch):
    import requests

    from app.services import osm_service

    def fail(*args, **kwargs):
        raise requests.ConnectionError("GET https://maps.example/search?q=12 Secret Street&lat=12.345678")

    monkeypatch.setattr(settings, "OSM_ENABLE_EXTERNAL_APIS", True)
    for method in ("get", "post"):
        monkeypatch.setattr(osm_service.requests, method, fail)
    integration_health.reset()
    searches = {
        "maps": lambda: client.post("/api/maps/geocode", json={"address": "12 Secret Street"}),
        "map_search": lambda: client.get("/api/maps/hospitals/nearby?lat=12.345678&lng=77.5&radius_km=3"),
    }
    for key, search in searches.items():
        search()
        assert integration_health.last(key)["ok"] is False  # the call was really made and failed
        status = client.get("/api/maps/status").get_data(as_text=True)
        assert "ConnectionError" in status and "Secret" not in status and "12.345678" not in status


# ---------------------------------------------------------------------------------------------
# Payments in live mode
# ---------------------------------------------------------------------------------------------


def test_live_payment_needs_its_own_order_and_a_signed_message(client, monkeypatch):
    import hashlib
    import hmac

    patient = _hdr(client, PATIENT)
    orders = [client.post("/api/payments/create-order", headers=patient, json={"doctor_id": "doc-1"}).get_json()["payment"] for _ in range(2)]
    monkeypatch.setattr(settings, "PAYMENT_MODE", "live")
    body = {"payment_id": orders[0]["id"], "razorpay_order_id": orders[0]["razorpay_order_id"], "razorpay_payment_id": "pay_1"}
    monkeypatch.setattr(settings, "RAZORPAY_KEY_SECRET", "")
    assert client.post("/api/payments/verify", headers=patient, json={**body, "razorpay_signature": "x"}).status_code == 503
    assert client.post("/api/payments/create-order", headers=patient, json={"doctor_id": "doc-1"}).status_code == 503
    monkeypatch.setattr(settings, "RAZORPAY_KEY_SECRET", "live-secret")
    proof = hmac.new(b"live-secret", f"{body['razorpay_order_id']}|pay_1".encode(), hashlib.sha256).hexdigest()
    assert client.post("/api/payments/verify", headers=patient, json={**body, "razorpay_signature": proof}).get_json()["payment"]["status"] == "paid"
    # The same proof must not confirm a second payment.
    reuse = client.post("/api/payments/verify", headers=patient, json={**body, "payment_id": orders[1]["id"], "razorpay_signature": proof})
    assert reuse.status_code == 400 and reuse.get_json()["error_code"] == "ORDER_MISMATCH"

    message = b'{"event_id": "evt_stage8"}'
    monkeypatch.setattr(settings, "RAZORPAY_WEBHOOK_SECRET", "")
    assert client.post("/api/payments/webhook", data=message, content_type="application/json").status_code == 400
    monkeypatch.setattr(settings, "RAZORPAY_WEBHOOK_SECRET", "hook-secret")
    signed = {"X-Razorpay-Signature": hmac.new(b"hook-secret", message, hashlib.sha256).hexdigest()}
    assert client.post("/api/payments/webhook", data=message, content_type="application/json").status_code == 400
    assert client.post("/api/payments/webhook", data=message, content_type="application/json", headers=signed).status_code == 200
