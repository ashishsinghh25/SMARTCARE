"""Stage 3: authentication, roles, ownership checks, sockets, rate limits, OTP and upload security.

Every test uses the throw-away test database (see conftest.py). Accounts created here use
example.org e-mail addresses and are deleted with the temporary folder.
"""
import io
import uuid

import pytest
from sqlalchemy import create_engine, text

from app.config.settings import settings
from app.services.firebase_service import firebase_gw
from app.services.user_service import get_user
from conftest import TEST_PASSWORD, TEST_SUPER_ADMIN_EMAIL, day

PATIENT = "demo.patient@example.org"
DOCTOR = "demo.doctor@example.org"
HOSPITAL_ADMIN = "demo.hospital@example.org"
DRIVER = "demo.driver@example.org"
LAB_ADMIN = "demo.lab@example.org"
PHARMACY_ADMIN = "demo.pharmacy@example.org"


def _login(client, identifier, password=TEST_PASSWORD):
    return client.post("/api/auth/login", json={"identifier": identifier, "password": password})


def _hdr(client, identifier, password=TEST_PASSWORD):
    res = _login(client, identifier, password)
    assert res.status_code == 200, res.get_json()
    return {"Authorization": f"Bearer {res.get_json()['access_token']}"}


def _register(client, role="patient", **extra):
    email = f"s3-{role}-{uuid.uuid4().hex[:8]}@example.org"
    body = {"role": role, "full_name": f"Stage3 {role}", "email": email, "password": "Stage3-Password-1", **extra}
    res = client.post("/api/auth/register", json=body)
    return res, email


def _new_patient(client):
    res, email = _register(client, "patient")
    assert res.status_code == 201, res.get_json()
    return res.get_json()["user"]["id"], {"Authorization": f"Bearer {res.get_json()['access_token']}"}


# ---------------------------------------------------------------------------------------------
# Demo accounts, roles and the single user source of truth
# ---------------------------------------------------------------------------------------------


def test_demo_accounts_are_fictional_and_no_super_admin_is_seeded(client):
    assert get_user("user-admin-1") is None  # no public super admin
    for uid, role in [
        ("user-patient-1", "patient"),
        ("user-doctor-1", "doctor"),
        ("user-hospital-1", "hospital_admin"),
        ("user-staff-1", "ambulance_driver"),
        ("user-diagnostic-1", "diagnostic_admin"),
        ("user-pharmacy-1", "pharmacy_admin"),
    ]:
        user = get_user(uid)
        assert user["role"] == role
        assert user["email"].endswith("@example.org")
        assert user["phone"].startswith("+9100000")  # non-dialable demo numbers
        assert user["data_classification"] == "SIMULATED DEMONSTRATION DATA"
        assert _login(client, user["email"]).status_code == 200
    assert firebase_gw.store.get_doc("laboratories", "lab-1")["admin_user_id"] == "user-diagnostic-1"
    assert firebase_gw.store.get_doc("pharmacies", "pharm-1")["admin_user_id"] == "user-pharmacy-1"
    profile = firebase_gw.store.get_doc("patient_profiles", "user-patient-1")
    assert profile["abha_id"] == ""
    assert all(c["phone"].startswith("+9100000") for c in profile["emergency_contacts"])


def test_super_admin_cannot_self_register(client):
    res, _ = _register(client, "super_admin")
    assert res.status_code == 403
    assert res.get_json()["error_code"] == "ROLE_NOT_ALLOWED"


def test_registration_of_new_roles(client):
    driver, _ = _register(client, "ambulance_driver")
    assert driver.status_code == 201
    assert driver.get_json()["user"]["role"] == "ambulance_driver"
    assert driver.get_json()["user"]["verification_status"] == "pending_verification"

    invited, _ = _register(client, "ambulance_driver", invite_code="HOSP1-STAFF-2026")
    assert invited.get_json()["user"]["verification_status"] == "verified"
    assert invited.get_json()["user"]["hospital_id"] == "hosp-1"

    legacy, _ = _register(client, "hospital_staff", staff_subrole="ambulance_driver", invite_code="HOSP1-STAFF-2026")
    assert legacy.get_json()["user"]["role"] == "ambulance_driver"  # old form, new role

    lab, _ = _register(client, "diagnostic_admin", organization_name="Stage3 Test Lab")
    assert lab.status_code == 201
    lab_uid = lab.get_json()["user"]["id"]
    owned = firebase_gw.store.query("laboratories", [("admin_user_id", "==", lab_uid)])
    assert len(owned) == 1 and owned[0]["verification_status"] == "pending_verification"
    public = client.get("/api/labs").get_json()["laboratories"]
    assert owned[0]["id"] not in {item["id"] for item in public}  # unverified labs are not listed

    pharmacy, _ = _register(client, "pharmacy_admin", organization_name="Stage3 Test Pharmacy")
    assert pharmacy.status_code == 201
    assert pharmacy.get_json()["user"]["role"] == "pharmacy_admin"


def test_invalid_doctor_fee_is_rejected_before_any_account_is_created(client):
    res, email = _register(client, "doctor", consultation_fee="lots")
    assert res.status_code == 422
    assert _login(client, email, "Stage3-Password-1").status_code == 401  # nothing half-created
    res, _ = _register(client, "doctor", consultation_fee=-5)
    assert res.status_code == 422


def test_accounts_live_only_in_sql(client):
    res, email = _register(client, "patient")
    uid = res.get_json()["user"]["id"]
    assert get_user(uid)["email"] == email
    assert firebase_gw.store.get_doc("users", uid) is None


def test_doctor_verification_is_scoped_and_updates_the_sql_account(client):
    res, email = _register(client, "doctor", hospital_id="hosp-2", medical_registration_number="S3-REG-1")
    uid = res.get_json()["user"]["id"]
    doctor = firebase_gw.store.query("doctor_profiles", [("user_id", "==", uid)])[0]

    # The demo hospital admin runs hosp-1, not hosp-2.
    denied = client.patch(f"/api/doctors/{doctor['id']}/verify", headers=_hdr(client, HOSPITAL_ADMIN))
    assert denied.status_code == 403

    ok = client.patch(f"/api/doctors/{doctor['id']}/verify", headers=_hdr(client, TEST_SUPER_ADMIN_EMAIL))
    assert ok.status_code == 200
    login = _login(client, email, "Stage3-Password-1").get_json()["user"]
    assert login["is_verified"] is True and login["verification_status"] == "verified"


def test_logout_revokes_the_token(client):
    headers = _hdr(client, PATIENT)
    assert client.get("/api/auth/profile", headers=headers).status_code == 200
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    after = client.get("/api/auth/profile", headers=headers)
    assert after.status_code == 401
    assert after.get_json()["error_code"] == "TOKEN_REVOKED"


def test_wrong_role_gets_403_and_missing_token_401(client):
    assert client.get("/api/admin/overview").status_code == 401
    assert client.get("/api/admin/overview", headers=_hdr(client, PATIENT)).status_code == 403
    assert client.get("/api/admin/overview", headers=_hdr(client, TEST_SUPER_ADMIN_EMAIL)).status_code == 200


# ---------------------------------------------------------------------------------------------
# Ownership: appointments, payments, refunds, prescriptions, lab bookings
# ---------------------------------------------------------------------------------------------


def _book_opd(client, headers, date, slot="09:30"):
    res = client.post(
        "/api/appointments/book",
        headers=headers,
        json={"hospital_id": "hosp-2", "department": "Orthopaedics", "appointment_date": date, "slot_time": slot, "visit_type": "in_person"},
    )
    assert res.status_code == 201, res.get_json()
    return res.get_json()["appointment"]["id"]


def test_only_the_owner_can_cancel_or_reschedule_an_appointment(client):
    appt_id = _book_opd(client, _hdr(client, PATIENT), day(29))
    _, other = _new_patient(client)
    assert client.patch(f"/api/appointments/{appt_id}/cancel", headers=other).status_code == 403
    resched = client.patch(
        f"/api/appointments/{appt_id}/reschedule", headers=other, json={"appointment_date": day(30), "slot_time": "10:30"}
    )
    assert resched.status_code == 403
    assert client.patch(f"/api/appointments/{appt_id}/cancel", headers=_hdr(client, PATIENT)).status_code == 200
    # Already cancelled: no second cancellation.
    assert client.patch(f"/api/appointments/{appt_id}/cancel", headers=_hdr(client, PATIENT)).status_code == 409


def _paid_booking(client, headers, date, slot):
    assert client.post(
        "/api/appointments/reserve", headers=headers, json={"doctor_id": "doc-1", "appointment_date": date, "slot_time": slot}
    ).status_code == 200
    order = client.post("/api/payments/create-order", headers=headers, json={"doctor_id": "doc-1", "amount_inr": 800})
    assert order.status_code == 201
    pay = order.get_json()["payment"]
    verified = client.post(
        "/api/payments/verify",
        headers=headers,
        json={"payment_id": pay["id"], "razorpay_order_id": pay["razorpay_order_id"], "razorpay_payment_id": "pay_s3", "razorpay_signature": "test_verified_sig"},
    )
    assert verified.status_code == 200
    book = client.post(
        "/api/appointments/book",
        headers=headers,
        json={"doctor_id": "doc-1", "appointment_date": date, "slot_time": slot, "visit_type": "online", "payment_id": pay["id"]},
    )
    assert book.status_code == 201, book.get_json()
    return pay["id"], book.get_json()["appointment"]["id"]


def test_payments_are_priced_by_the_server_and_used_once(client):
    headers = _hdr(client, PATIENT)
    mismatch = client.post("/api/payments/create-order", headers=headers, json={"doctor_id": "doc-1", "amount_inr": 1})
    assert mismatch.status_code == 409
    assert mismatch.get_json()["error_code"] == "PAYMENT_AMOUNT_MISMATCH"
    assert client.post("/api/payments/create-order", headers=headers, json={"doctor_id": "doc-1", "amount_inr": "x"}).status_code == 422

    pay_id, _ = _paid_booking(client, headers, day(22), "09:00")
    client.post("/api/appointments/reserve", headers=headers, json={"doctor_id": "doc-1", "appointment_date": day(23), "slot_time": "09:30"})
    reuse = client.post(
        "/api/appointments/book",
        headers=headers,
        json={"doctor_id": "doc-1", "appointment_date": day(23), "slot_time": "09:30", "visit_type": "online", "payment_id": pay_id},
    )
    assert reuse.status_code == 409


def test_refunds_only_by_the_hospital_of_the_appointment(client):
    pay_id, _ = _paid_booking(client, _hdr(client, PATIENT), day(24), "10:00")
    assert client.post(f"/api/payments/{pay_id}/refund", headers=_hdr(client, PATIENT)).status_code == 403

    other_admin, _ = _register(client, "hospital_admin", hospital_name="Stage3 Other Hospital")
    other_hdr = {"Authorization": f"Bearer {other_admin.get_json()['access_token']}"}
    denied = client.post(f"/api/payments/{pay_id}/refund", headers=other_hdr)
    assert denied.status_code == 403

    ok = client.post(f"/api/payments/{pay_id}/refund", headers=_hdr(client, HOSPITAL_ADMIN))
    assert ok.status_code == 200
    assert ok.get_json()["payment"]["status"] == "refunded"


def test_prescriptions_need_a_care_relationship(client):
    stranger_id, _ = _new_patient(client)
    res = client.post(
        "/api/prescriptions/create",
        headers=_hdr(client, DOCTOR),
        json={"patient_user_id": stranger_id, "medications": [{"name": "Paracetamol 500mg"}]},
    )
    assert res.status_code == 403
    assert res.get_json()["error_code"] == "NO_CARE_RELATIONSHIP"


def test_lab_bookings_are_visible_to_the_patient_and_the_lab_only(client):
    patient_id, patient_hdr = _new_patient(client)
    booked = client.post("/api/labs/bookings", headers=patient_hdr, json={"lab_id": "lab-1", "test_id": "test-1"})
    assert booked.status_code == 201
    booking_id = booked.get_json()["booking"]["id"]

    def ids(headers):
        return {b["id"] for b in client.get("/api/labs/bookings", headers=headers).get_json()["bookings"]}

    assert booking_id in ids(patient_hdr)
    assert booking_id in ids(_hdr(client, LAB_ADMIN))
    assert booking_id not in ids(_hdr(client, PHARMACY_ADMIN))
    assert booking_id not in ids(_hdr(client, PATIENT))


# ---------------------------------------------------------------------------------------------
# Emergency trips, ambulances, tracking sessions, emergency QR
# ---------------------------------------------------------------------------------------------


def _sos(client, headers):
    res = client.post("/api/emergency/request", headers=headers, json={"lat": 12.9784, "lng": 77.6408, "category": "cardiac"})
    assert res.status_code == 201, res.get_json()
    return res.get_json()["trip"]


def test_trip_details_and_status_are_owner_only(client):
    owner_id, owner = _new_patient(client)
    trip = _sos(client, owner)
    _, other = _new_patient(client)
    assert client.get(f"/api/emergency/trip/{trip['id']}", headers=other).status_code == 403
    assert client.patch(f"/api/trip/{trip['id']}/status", headers=other, json={"status": "completed"}).status_code == 403

    stranger_driver, _ = _register(client, "ambulance_driver")
    drv_hdr = {"Authorization": f"Bearer {stranger_driver.get_json()['access_token']}"}
    assert client.patch(f"/api/trip/{trip['id']}/status", headers=drv_hdr, json={"status": "completed"}).status_code == 403

    assert client.get(f"/api/emergency/trip/{trip['id']}", headers=owner).status_code == 200
    # Clean up: the assigned driver's hospital staff/super admin may complete it.
    assert client.patch(f"/api/trip/{trip['id']}/status", headers=_hdr(client, TEST_SUPER_ADMIN_EMAIL), json={"status": "completed"}).status_code == 200


def test_tracking_sessions_belong_to_the_trip_owner(client):
    _, owner = _new_patient(client)
    trip = _sos(client, owner)
    _, other = _new_patient(client)
    assert client.post("/api/maps/ambulance/sessions", headers=other, json={"trip_id": trip["id"]}).status_code == 403
    assert client.post("/api/maps/ambulance/sessions", headers=owner, json={}).status_code == 422
    created = client.post("/api/maps/ambulance/sessions", headers=owner, json={"trip_id": trip["id"]})
    assert created.status_code == 201
    assert client.get(f"/api/maps/ambulance/sessions/{trip['id']}", headers=other).status_code == 403
    assert client.get(f"/api/maps/ambulance/sessions/{trip['id']}", headers=owner).status_code == 200
    client.patch(f"/api/trip/{trip['id']}/status", headers=_hdr(client, TEST_SUPER_ADMIN_EMAIL), json={"status": "completed"})


def test_gps_pushes_need_the_ambulance_owner_and_honest_labels(client):
    driver = _hdr(client, DRIVER)  # demo driver operates amb-1 only
    assert client.post("/api/maps/ambulance/location", headers=driver, json={"lat": 12.97, "lng": 77.63}).status_code == 422
    denied = client.post("/api/maps/ambulance/location", headers=driver, json={"ambulance_id": "amb-2", "lat": 12.97, "lng": 77.63})
    assert denied.status_code == 403
    bad_source = client.post(
        "/api/maps/ambulance/location", headers=driver, json={"ambulance_id": "amb-1", "lat": 12.97, "lng": 77.63, "gps_source": "satellite"}
    )
    assert bad_source.status_code == 422
    ok = client.post("/api/maps/ambulance/location", headers=driver, json={"ambulance_id": "amb-1", "lat": 12.972, "lng": 77.632})
    assert ok.status_code == 200
    assert ok.get_json()["gps_label"] == "DEMO / SIMULATED"  # no source given -> never claimed as live
    assert client.post(
        "/api/maps/ambulance/location", headers=_hdr(client, PATIENT), json={"ambulance_id": "amb-1", "lat": 12.97, "lng": 77.63}
    ).status_code == 403


def test_emergency_qr_snapshot_for_first_responders_only(client):
    assert client.get("/api/patients/emergency-qr/SC-QR-DEMO-001", headers=_hdr(client, DRIVER)).status_code == 200
    assert client.get("/api/patients/emergency-qr/SC-QR-DEMO-001", headers=_hdr(client, PATIENT)).status_code == 200  # own QR
    _, other = _new_patient(client)
    assert client.get("/api/patients/emergency-qr/SC-QR-DEMO-001", headers=other).status_code == 403


# ---------------------------------------------------------------------------------------------
# Socket.IO authentication
# ---------------------------------------------------------------------------------------------


def _events(sock_client, name):
    return [e for e in sock_client.get_received() if e["name"] == name]


def test_fleet_dispatch_feed_requires_an_authenticated_fleet_user(app, client):
    from app import socketio

    anonymous = socketio.test_client(app, flask_test_client=client)
    anonymous.emit("join_fleet_dispatch", {})
    assert _events(anonymous, "fleet_dispatch_error")

    patient_token = _login(client, PATIENT).get_json()["access_token"]
    patient = socketio.test_client(app, flask_test_client=client)
    patient.emit("join_fleet_dispatch", {"token": patient_token})
    assert _events(patient, "fleet_dispatch_error")  # a patient is not linked to a hospital fleet

    driver_token = _login(client, DRIVER).get_json()["access_token"]
    driver = socketio.test_client(app, flask_test_client=client)
    driver.emit("join_fleet_dispatch", {"token": driver_token})
    assert _events(driver, "fleet_dispatch_joined")
    for c in (anonymous, patient, driver):
        c.disconnect()


def test_webrtc_rooms_require_a_participant_token(app, client):
    from app import socketio

    sock = socketio.test_client(app, flask_test_client=client)
    sock.emit("webrtc_join", {"room_id": "webrtc-anything"})
    assert _events(sock, "webrtc_error")
    sock.emit("webrtc_signal", {"room_id": "webrtc-anything", "type": "offer"})
    assert _events(sock, "webrtc_error")
    sock.disconnect()


# ---------------------------------------------------------------------------------------------
# Rate limiting and OTP
# ---------------------------------------------------------------------------------------------


def test_login_attempts_are_rate_limited(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    identifier = f"nobody-{uuid.uuid4().hex[:6]}@example.org"
    for _ in range(10):
        assert _login(client, identifier, "wrong-password").status_code == 401
    blocked = _login(client, identifier, "wrong-password")
    assert blocked.status_code == 429
    assert blocked.get_json()["error_code"] == "RATE_LIMITED"
    assert int(blocked.headers["Retry-After"]) > 0


def test_public_map_proxy_is_rate_limited(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    for _ in range(60):
        assert client.post("/api/maps/route", json={}).status_code == 422
    assert client.post("/api/maps/route", json={}).status_code == 429


def test_otp_is_never_shown_outside_demo_mode(client, monkeypatch):
    monkeypatch.setattr(settings, "OTP_DEMO_MODE", False)
    res = client.post("/api/auth/verify", json={"action": "request", "identifier": PATIENT})
    assert res.status_code == 503
    assert res.get_json()["error_code"] == "OTP_DELIVERY_NOT_CONFIGURED"
    assert "dev_otp_preview" not in res.get_json()
    abha = client.post("/api/abha/link", headers=_hdr(client, PATIENT), json={"action": "initiate", "abha_id": "demo.patient@sbx"})
    assert abha.status_code == 503
    assert "dev_otp_preview" not in abha.get_json()


def test_otp_locks_after_too_many_wrong_codes(client, monkeypatch):
    monkeypatch.setattr(settings, "OTP_DEMO_MODE", True)
    identifier = f"otp-{uuid.uuid4().hex[:6]}@example.org"
    res = client.post("/api/auth/verify", json={"action": "request", "identifier": identifier})
    assert res.status_code == 200 and res.get_json()["mode"] == "DEMO"
    code = res.get_json()["dev_otp_preview"]
    wrong = "000000" if code != "000000" else "111111"
    results = [
        client.post("/api/auth/verify", json={"action": "confirm", "identifier": identifier, "otp_code": wrong}).get_json()["error_code"]
        for _ in range(settings.OTP_MAX_ATTEMPTS)
    ]
    assert results[-1] == "OTP_LOCKED"
    after = client.post("/api/auth/verify", json={"action": "confirm", "identifier": identifier, "otp_code": code})
    assert after.status_code == 400  # the code was destroyed


def test_abha_transaction_cannot_be_completed_by_another_patient(client, monkeypatch):
    monkeypatch.setattr(settings, "OTP_DEMO_MODE", True)
    start = client.post("/api/abha/link", headers=_hdr(client, PATIENT), json={"action": "initiate", "abha_id": "demo.patient@sbx"})
    assert start.status_code == 200
    body = start.get_json()
    _, other = _new_patient(client)
    stolen = client.post("/api/abha/link", headers=other, json={"action": "confirm", "txn_id": body["txn_id"], "otp_code": body["dev_otp_preview"]})
    assert stolen.status_code == 400


# ---------------------------------------------------------------------------------------------
# Headers, request size, uploads
# ---------------------------------------------------------------------------------------------


def test_security_headers(client):
    res = client.get("/api/health")
    assert res.headers["X-Content-Type-Options"] == "nosniff"
    assert res.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in res.headers["Content-Security-Policy"]
    profile = client.get("/api/auth/profile", headers=_hdr(client, PATIENT))
    assert "no-store" in profile.headers["Cache-Control"]


def test_oversized_request_is_refused(client):
    big = io.BytesIO(b"a" * (settings.MAX_REQUEST_MB * 1024 * 1024 + 1024))
    res = client.post(
        "/api/records/upload",
        headers=_hdr(client, PATIENT),
        data={"file": (big, "big.txt")},
        content_type="multipart/form-data",
    )
    assert res.status_code == 413


def test_uploads_are_checked_by_content_and_served_safely(client):
    _, headers = _new_patient(client)
    fake_pdf = client.post(
        "/api/records/upload",
        headers=headers,
        data={"file": (io.BytesIO(b"<html><script>alert(1)</script></html>"), "report.pdf")},
        content_type="multipart/form-data",
    )
    assert fake_pdf.status_code == 422
    assert fake_pdf.get_json()["error_code"] == "UPLOAD_REJECTED"

    upload = client.post(
        "/api/records/upload",
        headers=headers,
        data={"file": (io.BytesIO(b"Hemoglobin: 13.1 g/dL"), "..\\..\\evil name.txt", "text/html")},
        content_type="multipart/form-data",
    )
    assert upload.status_code == 201, upload.get_json()
    record = upload.get_json()["record"]
    assert record["mime_type"].startswith("text/plain")  # the browser's text/html claim is ignored
    assert "/" not in record["file_name"] and "\\" not in record["file_name"] and ".." not in record["file_name"]

    download = client.get(f"/api/records/{record['id']}/download", headers=headers)
    assert download.status_code == 200
    assert download.headers["Content-Type"].startswith("text/plain")
    assert download.headers["Content-Disposition"].startswith("attachment;")

    patient_id, _ = _new_patient(client)
    to_patient = client.post(f"/api/records/{record['id']}/share", headers=headers, json={"grantee_user_id": patient_id})
    assert to_patient.status_code == 422
    # A demo account has a public password, so a non-demo patient's record is never shared with it.
    to_demo_doctor = client.post(f"/api/records/{record['id']}/share", headers=headers, json={"grantee_user_id": "user-doctor-1"})
    assert to_demo_doctor.status_code == 422
    registered, _ = _register(client, role="doctor")
    assert registered.status_code == 201, registered.get_json()
    doctor_id = registered.get_json()["user"]["id"]
    to_doctor = client.post(f"/api/records/{record['id']}/share", headers=headers, json={"grantee_user_id": doctor_id})
    assert to_doctor.status_code == 201, to_doctor.get_json()


def test_safe_filename_and_content_checks():
    from app.utils.file_validation import UploadRejected, mime_type_for, safe_filename, validate_upload

    assert safe_filename('../../etc/"x".pdf') == "x.pdf"
    assert safe_filename("..\\..\\evil name.txt") == "evil_name.txt"
    assert safe_filename("रिपोर्ट.png") == "document.png"  # non-ASCII names fall back safely
    assert safe_filename("script.html") == "script"  # disallowed extensions are dropped
    assert mime_type_for("a.html") == "application/octet-stream"
    assert validate_upload(b"%PDF-1.7 ...", "a.pdf") == "application/pdf"
    assert validate_upload(b"\x89PNG\r\n\x1a\n...", "a.png") == "image/png"
    for raw, name in [(b"MZ\x90\x00", "a.pdf"), (b"text", "a.jpg"), (b"\x00\x01", "a.txt"), (b"x", "a.exe"), (b"", "a.txt")]:
        with pytest.raises(UploadRejected):
            validate_upload(raw, name)


# ---------------------------------------------------------------------------------------------
# Demo identity corrections, role migration, private super admin
# ---------------------------------------------------------------------------------------------


def test_demo_account_correction_changes_only_seeded_demo_accounts(client):
    from app.db.demo_identity import apply_demo_identity_corrections
    from app.services.user_service import create_user, update_user
    from app.utils.security import hash_password

    update_user("user-patient-1", {"email": "patient@smartcare.in"})  # as seeded before Stage 3
    real_id = f"user-real-{uuid.uuid4().hex[:6]}"
    create_user(
        user_id=real_id,
        email="doctor@smartcare.in",  # a real person's account that happens to use an old value
        phone=None,
        password_hash=hash_password("Real-Password-1"),
        full_name="Real Person",
        role="patient",
        verification_status="verified",
        is_verified=True,
    )
    report = apply_demo_identity_corrections(sql=True, documents=False)
    assert {"table": "users", "id": "user-patient-1", "fields": ["email"]} in report
    assert get_user("user-patient-1")["email"] == "demo.patient@example.org"
    assert get_user(real_id)["email"] == "doctor@smartcare.in"  # untouched
    update_user(real_id, {"email": f"{real_id}@example.org"})


def test_role_migration_converts_legacy_drivers_and_reverts(tmp_path):
    from alembic import command

    from app.db.migrations import alembic_config

    engine = create_engine(f"sqlite:///{(tmp_path / 'roles.db').as_posix()}")
    with engine.begin() as conn:
        command.upgrade(alembic_config(conn), "0002_document_store")
        for uid, subrole in [("u-driver", "ambulance_driver"), ("u-nurse", "nurse")]:
            conn.execute(
                text(
                    "INSERT INTO users (id, email, phone, password_hash, full_name, role, approved_roles, verification_status,"
                    " is_verified, is_active, preferred_language, theme_preference, extra_data, created_at, updated_at)"
                    " VALUES (:id, :email, NULL, 'x', 'Legacy', 'hospital_staff', '[\"hospital_staff\"]', 'verified', 1, 1, 'en',"
                    " 'system', :extra, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                ),
                {"id": uid, "email": f"{uid}@example.org", "extra": '{"staff_subrole": "%s", "hospital_id": "hosp-1"}' % subrole},
            )
        command.upgrade(alembic_config(conn), "head")
        rows = dict(conn.execute(text("SELECT id, role FROM users")).all())
        assert rows == {"u-driver": "ambulance_driver", "u-nurse": "hospital_staff"}
        command.downgrade(alembic_config(conn), "0002_document_store")
        rows = dict(conn.execute(text("SELECT id, role FROM users")).all())
        assert rows == {"u-driver": "hospital_staff", "u-nurse": "hospital_staff"}
    engine.dispose()


def test_create_super_admin_script(client, monkeypatch, capsys):
    import scripts.create_super_admin as script

    monkeypatch.setattr(script, "_ask_password", lambda: "Private-Admin-Pass-2026")
    email = f"owner-{uuid.uuid4().hex[:6]}@example.org"
    assert script.main(["--email", email, "--name", "Owner"]) == 0
    assert _login(client, email, "Private-Admin-Pass-2026").get_json()["user"]["role"] == "super_admin"
    assert script.main(["--email", email]) == 1  # never overwrites an existing account
    monkeypatch.setattr(script, "_ask_password", lambda: "Another-Private-Pass-2026")
    assert script.main(["--email", email, "--reset-password"]) == 0
    assert _login(client, email, "Another-Private-Pass-2026").status_code == 200
    assert script.main(["--email", PATIENT, "--reset-password"]) == 1  # not a super admin
    assert script.main(["--email", "not-an-email"]) == 2
    capsys.readouterr()


@pytest.mark.parametrize("password", ["SmartCare@2026"])
def test_super_admin_with_public_password_refused_in_production(client, monkeypatch, password):
    from app.services.user_service import create_user
    from app.utils.security import hash_password

    email = f"risky-admin-{uuid.uuid4().hex[:6]}@example.org"
    create_user(
        user_id=f"user-risky-{uuid.uuid4().hex[:6]}",
        email=email,
        phone=None,
        password_hash=hash_password(password),
        full_name="Risky Admin",
        role="super_admin",
        verification_status="verified",
        is_verified=True,
    )
    monkeypatch.setattr(settings, "IS_PRODUCTION", True)
    res = _login(client, email, password)
    assert res.status_code == 403
    assert res.get_json()["error_code"] == "INSECURE_ADMIN_PASSWORD"


def test_staff_invite_codes_are_never_public(client):
    for url in ("/api/hospitals/nearby", "/api/hospitals/nearby?lat=12.97&lng=77.6", "/api/hospitals/hosp-1", "/api/hospitals/hosp-1/profile", "/api/hospitals/compare?ids=hosp-1,hosp-2"):
        res = client.get(url)
        assert res.status_code == 200, url
        text = res.get_data(as_text=True)
        assert "STAFF-2026" not in text and "invite_code" not in text and "admin_user_id" not in text, url
