"""Stage 4: the backend endpoints the role dashboards rely on.

Appointment responses (accept / reject / complete), records shared with a clinician, account profile
updates, Super Admin user management and audit logs, and the "verified doctor reverts to pending
after login" regression. Every test runs on the throw-away test database (conftest.py).
"""
import io
import uuid

from app.services.firebase_service import firebase_gw
from app.services.user_service import get_user
from conftest import TEST_PASSWORD, TEST_SUPER_ADMIN_EMAIL, TEST_SUPER_ADMIN_ID, day

PATIENT = "demo.patient@example.org"
DOCTOR = "demo.doctor@example.org"
HOSPITAL_ADMIN = "demo.hospital@example.org"


def _hdr(client, identifier, password=TEST_PASSWORD):
    res = client.post("/api/auth/login", json={"identifier": identifier, "password": password})
    assert res.status_code == 200, res.get_json()
    return {"Authorization": f"Bearer {res.get_json()['access_token']}"}


def _register(client, role="patient", **extra):
    email = f"s4-{role}-{uuid.uuid4().hex[:8]}@example.org"
    body = {"role": role, "full_name": f"Stage4 {role}", "email": email, "password": "Stage4-Password-1", **extra}
    res = client.post("/api/auth/register", json=body)
    assert res.status_code == 201, res.get_json()
    data = res.get_json()
    return data["user"]["id"], {"Authorization": f"Bearer {data['access_token']}"}, email


def _book_with_demo_doctor(client, headers, date, slot):
    """Book doc-1 (the demo doctor) through the normal reserve -> pay (TEST MODE) -> book flow."""
    assert client.post(
        "/api/appointments/reserve", headers=headers, json={"doctor_id": "doc-1", "appointment_date": date, "slot_time": slot}
    ).status_code == 200
    order = client.post("/api/payments/create-order", headers=headers, json={"doctor_id": "doc-1", "amount_inr": 800})
    assert order.status_code == 201, order.get_json()
    pay = order.get_json()["payment"]
    assert client.post(
        "/api/payments/verify",
        headers=headers,
        json={"payment_id": pay["id"], "razorpay_order_id": pay["razorpay_order_id"], "razorpay_payment_id": "pay_s4", "razorpay_signature": "test_verified_sig"},
    ).status_code == 200
    book = client.post(
        "/api/appointments/book",
        headers=headers,
        json={"doctor_id": "doc-1", "appointment_date": date, "slot_time": slot, "visit_type": "online", "payment_id": pay["id"]},
    )
    assert book.status_code == 201, book.get_json()
    return book.get_json()["appointment"]


# ---------------------------------------------------------------------------------------------
# Appointment responses
# ---------------------------------------------------------------------------------------------


def test_doctor_accepts_then_completes_and_patient_is_notified(client):
    _, patient, _ = _register(client)
    appt = _book_with_demo_doctor(client, patient, day(50), "09:00")
    doctor = _hdr(client, DOCTOR)

    accepted = client.patch(f"/api/appointments/{appt['id']}/respond", headers=doctor, json={"action": "accept"})
    assert accepted.status_code == 200, accepted.get_json()
    assert accepted.get_json()["appointment"]["doctor_response"] == "accepted"
    assert accepted.get_json()["appointment"]["status"] == "confirmed"

    done = client.patch(f"/api/appointments/{appt['id']}/respond", headers=doctor, json={"action": "complete"})
    assert done.status_code == 200
    assert done.get_json()["appointment"]["status"] == "completed"
    # A completed appointment cannot be changed again.
    again = client.patch(f"/api/appointments/{appt['id']}/respond", headers=doctor, json={"action": "reject", "reason": "late"})
    assert again.status_code == 409

    notes = client.get("/api/notifications", headers=patient).get_json()["notifications"]
    titles = {n["title"] for n in notes}
    assert {"Appointment Accepted", "Visit Completed"} <= titles


def test_reject_needs_a_reason_frees_the_slot_and_ends_the_care_relationship(client):
    patient_id, patient, _ = _register(client)
    appt = _book_with_demo_doctor(client, patient, day(51), "10:00")
    doctor = _hdr(client, DOCTOR)

    no_reason = client.patch(f"/api/appointments/{appt['id']}/respond", headers=doctor, json={"action": "reject"})
    assert no_reason.status_code == 422
    bad_action = client.patch(f"/api/appointments/{appt['id']}/respond", headers=doctor, json={"action": "delete"})
    assert bad_action.status_code == 422

    rejected = client.patch(
        f"/api/appointments/{appt['id']}/respond", headers=doctor, json={"action": "reject", "reason": "Doctor on leave"}
    )
    assert rejected.status_code == 200
    body = rejected.get_json()["appointment"]
    assert body["status"] == "rejected" and body["rejection_reason"] == "Doctor on leave"
    assert firebase_gw.store.get_doc("appointment_slots", f"doc-1__{day(51)}__10:00") is None

    # No active appointment any more, so the doctor may not write a prescription for this patient.
    rx = client.post(
        "/api/prescriptions/create",
        headers=doctor,
        json={"patient_user_id": patient_id, "diagnosis_summary": "x", "medications": [{"name": "y"}]},
    )
    assert rx.status_code == 403


def test_only_the_doctor_or_managing_admin_can_respond(client):
    _, patient, _ = _register(client)
    appt = _book_with_demo_doctor(client, patient, day(52), "11:00")

    # The patient cannot accept their own booking.
    assert client.patch(f"/api/appointments/{appt['id']}/respond", headers=patient, json={"action": "accept"}).status_code == 403
    # Another (pending, unrelated) doctor cannot respond.
    _, other_doctor, _ = _register(client, "doctor", speciality="Cardiology")
    assert client.patch(f"/api/appointments/{appt['id']}/respond", headers=other_doctor, json={"action": "accept"}).status_code == 403
    # Super admin can.
    sa = _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    assert client.patch(f"/api/appointments/{appt['id']}/respond", headers=sa, json={"action": "accept"}).status_code == 200
    assert client.patch("/api/appointments/appt-missing/respond", headers=sa, json={"action": "accept"}).status_code == 404


# ---------------------------------------------------------------------------------------------
# Records shared with a clinician
# ---------------------------------------------------------------------------------------------


def test_shared_with_me_lists_only_active_consents_without_file_contents(client):
    patient = _hdr(client, PATIENT)  # demo patient -> demo doctor
    up = client.post(
        "/api/records/upload",
        headers=patient,
        data={"title": "Stage4 Panel", "category": "lab_report", "file": (io.BytesIO(b"Hemoglobin: 13.0 g/dL"), "panel.txt")},
        content_type="multipart/form-data",
    )
    assert up.status_code == 201
    rec_id = up.get_json()["record"]["id"]
    share = client.post(f"/api/records/{rec_id}/share", headers=patient, json={"grantee_user_id": "user-doctor-1"})
    assert share.status_code == 201
    consent_id = share.get_json()["consent"]["id"]

    doctor = _hdr(client, DOCTOR)
    listed = client.get("/api/records/shared-with-me", headers=doctor)
    assert listed.status_code == 200
    mine = [r for r in listed.get_json()["records"] if r["record_id"] == rec_id]
    assert len(mine) == 1
    assert mine[0]["title"] == "Stage4 Panel" and mine[0]["patient_name"] == get_user("user-patient-1")["full_name"]
    assert "ocr_text_preview" not in mine[0] and "storage_key" not in mine[0]

    # Patients cannot call it; after revocation the record disappears from the list.
    assert client.get("/api/records/shared-with-me", headers=patient).status_code == 403
    assert client.patch(f"/api/records/consents/{consent_id}/revoke", headers=patient).status_code == 200
    after = client.get("/api/records/shared-with-me", headers=doctor).get_json()["records"]
    assert all(r["record_id"] != rec_id for r in after)


# ---------------------------------------------------------------------------------------------
# Account profile
# ---------------------------------------------------------------------------------------------


def test_account_profile_update_allows_name_and_language_only(client):
    user_id, headers, _ = _register(client)
    ok = client.patch("/api/auth/profile", headers=headers, json={"full_name": "Stage4 Renamed", "preferred_language": "hi"})
    assert ok.status_code == 200, ok.get_json()
    assert ok.get_json()["user"]["full_name"] == "Stage4 Renamed"
    assert get_user(user_id)["preferred_language"] == "hi"

    for body in ({"role": "super_admin"}, {"email": "x@example.org"}, {"verification_status": "verified"}):
        res = client.patch("/api/auth/profile", headers=headers, json=body)
        assert res.status_code == 422 and res.get_json()["error_code"] == "FIELD_NOT_EDITABLE"
    assert client.patch("/api/auth/profile", headers=headers, json={"full_name": "x"}).status_code == 422
    assert client.patch("/api/auth/profile", headers=headers, json={"preferred_language": "zz"}).status_code == 422
    assert client.patch("/api/auth/profile", headers=headers, json={}).status_code == 422
    assert get_user(user_id)["role"] == "patient"


# ---------------------------------------------------------------------------------------------
# Super Admin: users and audit logs
# ---------------------------------------------------------------------------------------------


def test_super_admin_lists_users_with_masked_phones(client):
    sa = _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    res = client.get("/api/admin/users?role=doctor&limit=500", headers=sa)
    assert res.status_code == 200
    data = res.get_json()
    assert data["limit"] == 200  # capped
    assert data["users"] and all(u["role"] == "doctor" for u in data["users"])
    assert "password_hash" not in data["users"][0] and "phone" not in data["users"][0]
    demo = [u for u in data["users"] if u["id"] == "user-doctor-1"][0]
    assert demo["is_demo"] is True and demo["phone_masked"].endswith("0002") and "•" in demo["phone_masked"]
    assert data["role_counts"]["patient"] >= 1

    assert client.get("/api/admin/users", headers=_hdr(client, PATIENT)).status_code == 403
    assert client.get("/api/admin/users", headers=_hdr(client, HOSPITAL_ADMIN)).status_code == 403


def test_suspending_a_user_ends_their_sessions_and_is_audited(client):
    user_id, headers, email = _register(client)
    sa = _hdr(client, TEST_SUPER_ADMIN_EMAIL)

    assert client.patch(f"/api/admin/users/{user_id}/status", headers=sa, json={"is_active": False}).status_code == 422
    off = client.patch(f"/api/admin/users/{user_id}/status", headers=sa, json={"is_active": False, "reason": "Stage4 test"})
    assert off.status_code == 200 and off.get_json()["user"]["is_active"] is False

    # The existing token stops working at once, and a new login is refused.
    assert client.get("/api/auth/profile", headers=headers).status_code == 401
    login = client.post("/api/auth/login", json={"identifier": email, "password": "Stage4-Password-1"})
    assert login.status_code == 403

    on = client.patch(f"/api/admin/users/{user_id}/status", headers=sa, json={"is_active": True, "reason": "Stage4 restore"})
    assert on.status_code == 200
    assert client.post("/api/auth/login", json={"identifier": email, "password": "Stage4-Password-1"}).status_code == 200

    logs = client.get(f"/api/admin/audit-logs?action=USER_DEACTIVATED", headers=sa).get_json()["audit_logs"]
    assert any(entry["resource_id"] == user_id for entry in logs)
    assert all(entry["action"] == "USER_DEACTIVATED" for entry in logs)


def test_super_admin_accounts_and_self_are_protected(client):
    sa = _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    me = client.patch(f"/api/admin/users/{TEST_SUPER_ADMIN_ID}/status", headers=sa, json={"is_active": False, "reason": "x"})
    assert me.status_code == 403 and me.get_json()["error_code"] == "SELF_CHANGE_FORBIDDEN"
    assert client.patch("/api/admin/users/user-missing/status", headers=sa, json={"is_active": False, "reason": "x"}).status_code == 404
    assert client.get("/api/admin/audit-logs", headers=_hdr(client, DOCTOR)).status_code == 403


def test_benefit_moderation_validates_status(client):
    sa = _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    benefit = firebase_gw.store.add_doc("benefits", {"title": "Stage4 benefit", "status": "pending"})
    assert client.post(f"/api/admin/benefits/moderate/{benefit['id']}", headers=sa, json={"status": "hacked"}).status_code == 422
    ok = client.post(f"/api/admin/benefits/moderate/{benefit['id']}", headers=sa, json={"status": "approved"})
    assert ok.status_code == 200 and ok.get_json()["benefit"]["status"] == "approved"


# ---------------------------------------------------------------------------------------------
# Input checks behind the dashboards' forms
# ---------------------------------------------------------------------------------------------


def test_hospital_capacity_numbers_are_validated_and_blank_means_unchanged(client):
    sa = _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    hid = "hfr-hosp-1"
    before = client.get(f"/api/hfr/hospitals/{hid}").get_json()["emergency_services"]

    for bad in ("abc", -1, 100_001):
        res = client.put(f"/api/hfr/hospitals/{hid}", headers=sa, json={"emergency_services": {"icu_beds_available": bad}})
        assert res.status_code == 422, (bad, res.get_json())
    assert client.put(f"/api/hfr/hospitals/{hid}", headers=sa, json={"emergency_services": "x"}).status_code == 422

    # Blank fields are "not reported": the stored values stay as they were.
    blank = client.put(
        f"/api/hfr/hospitals/{hid}", headers=sa, json={"emergency_services": {"icu_beds_available": "", "ventilators_available": None}}
    )
    assert blank.status_code == 200, blank.get_json()
    after = client.get(f"/api/hfr/hospitals/{hid}").get_json()["emergency_services"]
    assert after["icu_beds_available"] == before["icu_beds_available"]
    assert after["ventilators_available"] == before["ventilators_available"]

    ok = client.put(f"/api/hfr/hospitals/{hid}", headers=sa, json={"emergency_services": {"icu_beds_available": "7"}})
    assert ok.status_code == 200
    assert client.get(f"/api/hfr/hospitals/{hid}").get_json()["emergency_services"]["icu_beds_available"] == 7


def test_emergency_contacts_are_limited_to_name_relation_phone(client):
    _, headers, _ = _register(client)
    good = client.put(
        "/api/patients/profile",
        headers=headers,
        json={"emergency_contacts": [{"name": "Stage4 Contact", "relation": "Friend", "phone": "+910000099999"}]},
    )
    assert good.status_code == 200, good.get_json()
    extra_field = client.put("/api/patients/profile", headers=headers, json={"emergency_contacts": [{"name": "x", "notes": "y"}]})
    assert extra_field.status_code == 422
    too_long = client.put("/api/patients/profile", headers=headers, json={"emergency_contacts": [{"name": "x" * 121}]})
    assert too_long.status_code == 422
    not_text = client.put("/api/patients/profile", headers=headers, json={"emergency_contacts": [{"name": {"a": 1}}]})
    assert not_text.status_code == 422


# ---------------------------------------------------------------------------------------------
# §7 regression: a verified doctor must stay verified after logging in again
# ---------------------------------------------------------------------------------------------


def test_verified_doctor_stays_verified_after_login(client):
    user_id, _, email = _register(client, "doctor", speciality="Dermatology")
    profile = firebase_gw.store.query("doctor_profiles", [("user_id", "==", user_id)])[0]
    assert profile["verification_status"] == "pending_verification"

    sa = _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    assert client.patch(f"/api/doctors/{profile['id']}/verify", headers=sa).status_code == 200

    for _ in range(2):
        login = client.post("/api/auth/login", json={"identifier": email, "password": "Stage4-Password-1"})
        assert login.status_code == 200
        assert login.get_json()["user"]["verification_status"] == "verified"
    headers = {"Authorization": f"Bearer {login.get_json()['access_token']}"}
    assert client.get("/api/auth/profile", headers=headers).get_json()["user"]["verification_status"] == "verified"


# ---------------------------------------------------------------------------------------------
# The demo sign-ins are public: they never show details of non-demo patients
# ---------------------------------------------------------------------------------------------


def test_demo_staff_never_see_names_or_reasons_of_non_demo_patients(client):
    patient_id, patient, _ = _register(client)
    appt = _book_with_demo_doctor(client, patient, day(57), "09:30")
    firebase_gw.store.set_doc("appointments", appt["id"], {"reason": "private reason"}, merge=True)

    def mine(response):
        assert response.status_code == 200, response.get_json()
        return next(a for a in response.get_json()["appointments"] if a["id"] == appt["id"])

    doctor, admin = _hdr(client, DOCTOR), _hdr(client, HOSPITAL_ADMIN)
    for shown in (
        mine(client.get("/api/appointments", headers=doctor)),
        mine(client.get("/api/appointments", headers=admin)),
        mine(client.get("/api/admin/hospital-dashboard", headers=admin)),
        client.patch(f"/api/appointments/{appt['id']}/respond", headers=doctor, json={"action": "accept"}).get_json()["appointment"],
    ):
        assert "hidden" in shown["patient_name"] and shown["reason"] == "" and shown["patient_details_hidden"] is True
    # The patient, and the super admin, still see everything; the stored record is unchanged.
    assert mine(client.get("/api/appointments", headers=patient))["reason"] == "private reason"
    assert mine(client.get("/api/appointments", headers=_hdr(client, TEST_SUPER_ADMIN_EMAIL)))["patient_name"] == "Stage4 patient"
    assert firebase_gw.store.get_doc("appointments", appt["id"])["patient_name"] == "Stage4 patient"
    assert patient_id == appt["patient_user_id"]


def test_non_demo_records_cannot_reach_a_demo_account(client):
    _, patient, _ = _register(client)
    up = client.post(
        "/api/records/upload",
        headers=patient,
        data={"title": "Own report", "category": "lab_report", "file": (io.BytesIO(b"Hemoglobin: 13.0 g/dL"), "own.txt")},
        content_type="multipart/form-data",
    )
    rec_id = up.get_json()["record"]["id"]
    share = client.post(f"/api/records/{rec_id}/share", headers=patient, json={"grantee_user_id": "user-doctor-1"})
    assert share.status_code == 422 and share.get_json()["error_code"] == "DEMO_RECIPIENT"
    # Even an older share (made before this rule) no longer opens.
    firebase_gw.store.set_doc("medical_records", rec_id, {"shared_with": ["user-doctor-1"]}, merge=True)
    firebase_gw.store.add_doc("consent_records", {"grantee_user_id": "user-doctor-1", "record_id": rec_id, "status": "active"})
    doctor = _hdr(client, DOCTOR)
    assert all(r["record_id"] != rec_id for r in client.get("/api/records/shared-with-me", headers=doctor).get_json()["records"])
    assert client.get(f"/api/records/{rec_id}/download", headers=doctor).status_code == 403


def test_demo_hospital_sees_sos_demonstrations_only_roughly(client):
    _, patient, _ = _register(client)
    made = client.post(
        "/api/emergency/request", headers=patient, json={"category": "Cardiac", "severity": "critical", "notes": "private note", "lat": 12.971634, "lng": 77.594583}
    )
    assert made.status_code == 201, made.get_json()
    trip = made.get_json()["trip"]
    assert trip["hospital_id"], trip
    admin = _hdr(client, HOSPITAL_ADMIN)
    hospital_ids = client.get("/api/admin/hospital-dashboard", headers=admin).get_json()["managed_hospital_ids"]
    firebase_gw.store.set_doc("trips", trip["id"], {"hospital_id": hospital_ids[0]}, merge=True)

    seen = next(t for t in client.get("/api/emergency/requests", headers=admin).get_json()["trips"] if t["id"] == trip["id"])
    detail = client.get(f"/api/emergency/trip/{trip['id']}", headers=admin).get_json()["trip"]
    for view in (seen, detail):
        assert "hidden" in view["patient_name"] and view["notes"] == "" and view["route_to_patient"] == []
        assert view["patient_lat"] == 12.97 and view["patient_lng"] == 77.59
    own = client.get(f"/api/emergency/trip/{trip['id']}", headers=patient).get_json()["trip"]
    assert own["notes"] == "private note" and own["patient_lat"] == 12.971634


def test_admin_analytics_holds_counts_only(client):
    assert client.get("/api/admin/analytics", headers=_hdr(client, HOSPITAL_ADMIN)).status_code == 403
    res = client.get("/api/admin/analytics", headers=_hdr(client, TEST_SUPER_ADMIN_EMAIL))
    assert res.status_code == 200, res.get_json()
    data = res.get_json()
    assert sum(data["per_day"]["users"].values()) >= 1 and data["users_by_role"]["patient"] >= 1
    assert all(isinstance(n, int) for days in data["per_day"].values() for n in days.values())
    assert "@" not in res.get_data(as_text=True)
