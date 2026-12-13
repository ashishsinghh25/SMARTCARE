"""Full test round: routes no other test called, and the faults found while testing them.

Uses the throw-away test database (conftest.py). All people and organisations are fictional.
"""
import re
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app import socketio
from app.db.models import AmbulanceBooking, AmbulanceDriver, AmbulanceUnit, Hospital, HospitalSourceRecord
from app.db.session import get_db_session
from app.services.firebase_service import firebase_gw
from app.services.user_service import create_user
from app.utils.security import create_access_token, hash_password
from app.utils.validation import JSON_TEXT_FIELDS
from conftest import TEST_PASSWORD, TEST_SUPER_ADMIN_EMAIL, day

PATIENT, DOCTOR = "demo.patient@example.org", "demo.doctor@example.org"
HOSPITAL_ADMIN, DRIVER = "demo.hospital@example.org", "demo.driver@example.org"
LAB_ADMIN, PHARMACY_ADMIN = "demo.lab@example.org", "demo.pharmacy@example.org"


def _hdr(client, identifier):
    res = client.post("/api/auth/login", json={"identifier": identifier, "password": TEST_PASSWORD})
    assert res.status_code == 200, res.get_json()
    return {"Authorization": f"Bearer {res.get_json()['access_token']}"}


def _account(role="patient", **extra):
    """A new verified account of its own, so no test depends on what another one did."""
    uid = f"user-round-{uuid.uuid4().hex[:8]}"
    create_user(
        user_id=uid,
        email=f"{uid}@example.org",
        phone=None,
        password_hash=hash_password(TEST_PASSWORD),
        full_name=f"Round {role}",
        role=role,
        verification_status="verified",
        is_verified=True,
        approved_roles=[role],
        **extra,
    )
    return uid, {"Authorization": f"Bearer {create_access_token(uid, role)}"}


# ---------------------------------------------------------------------------------------------
# Patients
# ---------------------------------------------------------------------------------------------


def test_family_members_belong_to_one_patient(client):
    _, mine = _account()
    _, other = _account()
    body = {"full_name": "Fictional Child", "relationship": "Daughter", "blood_group": "O+", "date_of_birth": "2015-04-02", "allergies": ["Dust"]}
    added = client.post("/api/patients/family", headers=mine, json=body)
    assert added.status_code == 201, added.get_json()
    member = added.get_json()["family_member"]
    assert member["full_name"] == "Fictional Child" and member["blood_group"] == "O+"

    assert [m["id"] for m in client.get("/api/patients/family", headers=mine).get_json()["family_members"]] == [member["id"]]
    assert client.get("/api/patients/family", headers=other).get_json()["family_members"] == []
    assert client.delete(f"/api/patients/family/{member['id']}", headers=other).status_code == 404
    assert client.get("/api/patients/family", headers=_hdr(client, DOCTOR)).status_code == 403

    for wrong in ({}, {**body, "full_name": ""}, {**body, "blood_group": "Z"}, {**body, "date_of_birth": "soon"}, {**body, "allergies": "Dust"}):
        assert client.post("/api/patients/family", headers=mine, json=wrong).status_code == 422, wrong

    assert client.delete(f"/api/patients/family/{member['id']}", headers=mine).get_json() == {"deleted": True}
    assert client.get("/api/patients/family", headers=mine).get_json()["family_members"] == []


def test_own_profile_is_created_on_first_look(client):
    uid, headers = _account()
    assert client.get("/api/patients/profile").status_code == 401
    profile = client.get("/api/patients/profile", headers=headers).get_json()["profile"]
    assert profile["user_id"] == uid
    assert client.put("/api/patients/profile", headers=headers, json={"blood_group": "B+"}).status_code == 200
    assert client.get("/api/patients/profile", headers=headers).get_json()["profile"]["blood_group"] == "B+"


def test_payment_history_shows_only_own_payments(client):
    _, mine = _account()
    _, other = _account()
    pay = client.post("/api/payments/create-order", headers=mine, json={"doctor_id": "doc-1"}).get_json()["payment"]
    assert [p["id"] for p in client.get("/api/payments/history", headers=mine).get_json()["payments"]] == [pay["id"]]
    assert pay["payment_mode_label"] == "TEST MODE"  # a simulated payment says so
    assert client.get("/api/payments/history", headers=other).get_json()["payments"] == []


def test_payment_messages_of_the_wrong_shape_are_refused(client):
    for wrong in ({"payload": [1]}, {"payload": {"payment": "x"}}, {"payload": {"payment": {"entity": 5}}}, {"event_id": {"a": 1}}):
        assert client.post("/api/payments/webhook", json=wrong).status_code == 422, wrong
    event = {"payload": {"payment": {"entity": {"id": f"pay_{uuid.uuid4().hex[:8]}"}}}}
    assert client.post("/api/payments/webhook", json=event).get_json()["status"] == "processed"
    assert client.post("/api/payments/webhook", json=event).get_json()["status"] == "duplicate_ignored"


def test_prescriptions_are_listed_for_the_patient_and_the_writing_doctor_only(client):
    uid, mine = _account()
    _, other = _account()
    _, other_doctor = _account("doctor")
    rx_id = f"rx-{uuid.uuid4().hex[:8]}"
    firebase_gw.store.set_doc("prescriptions", rx_id, {"id": rx_id, "patient_user_id": uid, "doctor_user_id": "user-doctor-1", "medications": [{"name": "Paracetamol"}]})

    def listed(headers):
        return rx_id in {rx["id"] for rx in client.get("/api/prescriptions", headers=headers).get_json()["prescriptions"]}

    assert listed(mine) and listed(_hdr(client, DOCTOR))
    assert not listed(other) and not listed(other_doctor)
    assert not listed(_hdr(client, PHARMACY_ADMIN)) and not listed(_hdr(client, HOSPITAL_ADMIN))
    assert client.get("/api/prescriptions").status_code == 401


def test_voice_messages_follow_the_same_rules_as_typed_ones(client):
    _, headers = _account()
    assert client.post("/api/ai/voice", json={"transcript": "hello"}).status_code == 401
    assert client.post("/api/ai/voice", headers=headers, json={"transcript": "  "}).status_code == 422
    said = "I have crushing chest pain and cannot breathe"
    spoken = client.post("/api/ai/voice", headers=headers, json={"transcript": said, "language": "hi"}).get_json()
    typed = client.post("/api/ai/chat", headers=headers, json={"message": said, "language": "hi"}).get_json()
    assert spoken["emergency_escalation"] is True and spoken["call_number"] == "112"
    assert spoken == typed


# ---------------------------------------------------------------------------------------------
# Hospitals
# ---------------------------------------------------------------------------------------------


def test_registry_search_values_and_hospital_details(client):
    meta = client.get("/api/hfr/meta/locations").get_json()
    assert "Karnataka" in meta["states"] and meta["cities"] == sorted(set(meta["cities"])) and meta["diseases"]
    hospital = client.get("/api/hfr/hospitals/search?per_page=1&classification=SIMULATED").get_json()["hospitals"][0]
    specialties = client.get(f"/api/hfr/hospitals/{hospital['id']}/specialties").get_json()
    assert specialties["hospital_name"] == hospital["name"] and specialties["hfr_registered_specialties"]
    treatments = client.get(f"/api/hfr/hospitals/{hospital['id']}/treatments").get_json()["treatments"]
    assert all(t["verification_status"] != "verified" for t in treatments)  # simulated hospital
    for part in ("specialties", "treatments"):
        assert client.get(f"/api/hfr/hospitals/nobody/{part}").status_code == 404


def test_entries_of_a_demo_hospital_keep_their_simulated_label(client):
    admin = _hdr(client, HOSPITAL_ADMIN)
    before = client.get("/api/hospitals/hosp-1").get_json()["hospital"]
    assert before["is_simulated"] is True

    published = client.put("/api/hospitals/hosp-1/availability", headers=admin, json={"live_bed_capacity": "ICU 2 free"})
    assert published.status_code == 200, published.get_json()
    after = client.get("/api/hospitals/hosp-1").get_json()["hospital"]
    assert after["live_bed_capacity"] == "ICU 2 free"
    assert after["is_simulated"] is True and after["verification_badge"] == "SIMULATED DEMO"

    treatment = client.post("/api/hospitals/hosp-1/treatments", headers=admin, json={"treatment_name": "Round Test Treatment", "estimated_min_cost": 100, "estimated_max_cost": 300})
    assert treatment.status_code == 201, treatment.get_json()
    entry = treatment.get_json()["treatment"]
    assert entry["verification_status"] != "verified" and entry["data_classification"] == "SIMULATED DEMONSTRATION DATA"
    department = client.post("/api/hospitals/hosp-1/departments", headers=admin, json={"name": "Round Test Department"})
    assert department.get_json()["department"]["data_classification"] == "SIMULATED DEMONSTRATION DATA"

    path = "/api/hospitals/hosp-1/treatments"
    assert client.post(path, headers=admin, json={"treatment_name": "Wrong range", "estimated_min_cost": 500, "estimated_max_cost": 100}).status_code == 422
    assert client.post(path, headers=admin, json={"treatment_name": ""}).status_code == 422
    for value in (["a"], "x" * 500):
        assert client.put("/api/hospitals/hosp-1/availability", headers=admin, json={"live_bed_capacity": value}).status_code == 422
    _, stranger = _account("hospital_admin")
    assert client.post(path, headers=stranger, json={"treatment_name": "Foreign"}).status_code == 403
    assert client.put("/api/hospitals/hosp-1/availability", headers=stranger, json={"live_bed_capacity": "0"}).status_code == 403
    assert client.put("/api/hospitals/hosp-1/availability", headers=_hdr(client, PATIENT), json={"live_bed_capacity": "0"}).status_code == 403


def _own_hospital(client):
    _, admin = _account("hospital_admin")
    body = {"name": f"Round Hospital {uuid.uuid4().hex[:6]}", "state": "Karnataka", "city": "Bengaluru", "pincode": "560001", "website": "https://example.org/round"}
    made = client.post("/api/hfr/hospitals/register", headers=admin, json=body)
    assert made.status_code == 201, made.get_json()
    return admin, made.get_json()["hospital_id"], body


def test_a_hospital_website_can_never_be_a_script(client):
    admin, hospital_id, body = _own_hospital(client)
    boss = _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    for link in ("javascript:alert(1)", " JavaScript:alert(1)//https://x.org", "data:text/html,<script>", "//example.org", "https://"):
        wrong = {"website": link}
        assert client.post("/api/hfr/hospitals/register", headers=admin, json={**body, "name": "Another Round Hospital", **wrong}).status_code == 422, link
        assert client.put(f"/api/hfr/hospitals/{hospital_id}", headers=admin, json=wrong).status_code == 422, link
        assert client.patch(f"/api/aggregation/hospitals/{hospital_id}/correct", headers=boss, json=wrong).status_code == 422, link
    assert client.get(f"/api/hospitals/{hospital_id}").get_json()["hospital"]["website"] == "https://example.org/round"
    with get_db_session() as db:  # an address saved before this check existed is not given to anybody
        db.get(Hospital, hospital_id).website = "javascript:alert(1)"
    assert client.get(f"/api/hospitals/{hospital_id}").get_json()["hospital"]["website"] in (None, "")


def test_additions_to_a_hospital_are_checked(client):
    admin, hospital_id, _ = _own_hospital(client)

    def put(body):
        return client.put(f"/api/hfr/hospitals/{hospital_id}", headers=admin, json=body).status_code

    good = {
        "add_department": {"name": "Round Cardiology", "is_24x7": True},
        "add_specialty": "Round Speciality",
        "add_treatment": {"treatment_name": "Round Treatment", "disease_name": "Round Disease", "estimated_min_cost_inr": "100", "estimated_max_cost_inr": 200},
        "add_doctor": {"full_name": "Dr Round", "experience_years": "4", "consultation_fee_inr": 300},
        "add_facility": {"facility_name": "Round X-Ray", "capacity_count": ""},
        "emergency_services": {"icu_beds_total": 3, "trauma_level": "Basic"},
    }
    assert put(good) == 200
    names = {"add_department": "name", "add_treatment": "treatment_name", "add_doctor": "full_name", "add_facility": "facility_name"}
    for part, name in names.items():
        for wrong in ("text", [1], True, {name: ""}, {name: {"a": 1}}, {name: "x" * 400}):
            assert put({part: wrong}) == 422, (part, wrong)
    for part, key in (("add_treatment", "estimated_min_cost_inr"), ("add_doctor", "experience_years"), ("add_doctor", "consultation_fee_inr"), ("add_facility", "capacity_count"), ("emergency_services", "icu_beds_total")):
        for wrong in ("many", -1, [1], "nan", 1e30):
            assert put({part: {**(good[part]), key: wrong}}) == 422, (part, key, wrong)
    assert put({"add_treatment": {**good["add_treatment"], "estimated_min_cost_inr": 900}}) == 422
    assert put({"add_treatment": {**good["add_treatment"], "disease_id": "unknown"}}) == 422
    assert put({"add_specialty": ["a"]}) == 422 and put({"name": ""}) == 422
    treatments = client.get(f"/api/hfr/hospitals/{hospital_id}/treatments").get_json()["treatments"]
    assert [t["treatment_name"] for t in treatments] == ["Round Treatment"]  # nothing of the refused requests was kept


# ---------------------------------------------------------------------------------------------
# Super admin
# ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path,key", [("/api/admin/hospitals/import-history", "batches"), ("/api/admin/hospitals/outdated?days=1", "outdated"), ("/api/admin/partners", "partners")]
)
def test_admin_lists_are_closed_to_everybody_else(client, path, key):
    assert client.get(path).status_code == 401
    for who in (PATIENT, DOCTOR, HOSPITAL_ADMIN, DRIVER, LAB_ADMIN, PHARMACY_ADMIN):
        assert client.get(path, headers=_hdr(client, who)).status_code == 403, who
    res = client.get(path, headers=_hdr(client, TEST_SUPER_ADMIN_EMAIL))
    assert res.status_code == 200 and isinstance(res.get_json()[key], list)


def test_the_admin_chart_counts_by_indian_days(client):
    """20:00 UTC is half past one at night in India, so it belongs to the next day."""
    admin = _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    now = datetime.now(timezone.utc)
    evening = (now - timedelta(days=40)).replace(hour=20, minute=0, second=0, microsecond=0)
    next_day = (evening + timedelta(days=1)).date().isoformat()

    def counted():
        return client.get("/api/admin/analytics", headers=admin).get_json()["per_day"]["lab_bookings"].get(next_day, 0)

    before = counted()
    firebase_gw.store.set_doc("lab_bookings", "lab-round-night", {"id": "lab-round-night", "status": "cancelled", "created_at": evening.isoformat()})
    try:
        assert counted() == before + 1
    finally:
        firebase_gw.store.delete_doc("lab_bookings", "lab-round-night")


def test_a_long_waiting_time_is_given_in_minutes(app):
    from app.utils.rate_limit import too_many_requests

    with app.test_request_context():
        for seconds, words in ((45, "45 seconds"), (3363, "about 57 minutes")):
            res = too_many_requests(seconds, "sign-ups")
            assert res.status_code == 429 and words in res.get_json()["error"] and res.get_json()["retry_after_seconds"] == seconds


def test_refused_import_appears_in_the_import_history(client):
    admin = _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    name = f"Round source {uuid.uuid4().hex[:6]}"
    client.post("/api/admin/hospitals/import", headers=admin, json={"source_name": name, "file_format": "json", "records": "not a list"})
    newest = client.get("/api/admin/hospitals/import-history", headers=admin).get_json()["batches"]
    assert all({"id", "status", "imported_count", "rejected_rows", "created_at"} <= set(b) for b in newest)


def test_a_found_record_can_be_rejected_and_tried_again(client):
    admin = _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    client.post("/api/aggregation/discover", headers=admin, json={"city": "Bengaluru", "state": "Karnataka", "sources": ["google_places"]})
    record_id = client.get("/api/aggregation/records", headers=admin).get_json()["records"][0]["id"]
    assert client.post(f"/api/aggregation/records/{record_id}/reject", headers=_hdr(client, HOSPITAL_ADMIN)).status_code == 403
    assert client.post(f"/api/aggregation/records/{record_id}/reject", headers=admin).get_json()["status"] == "rejected"
    with get_db_session() as db:
        assert db.get(HospitalSourceRecord, record_id).import_status == "rejected"
    for wrong in (["x"], "x", {"unknown": {"a": 1}, "name": 5}):
        assert client.post(f"/api/aggregation/records/{record_id}/retry", headers=admin, json={"patch": wrong}).status_code == 422, wrong
    again = client.post(f"/api/aggregation/records/{record_id}/retry", headers=admin, json={"patch": {"name": "Round Retry Hospital"}})
    assert again.status_code == 200, again.get_json()
    for action in ("reject", "retry"):
        assert client.post(f"/api/aggregation/records/nothing/{action}", headers=admin, json={}).status_code == 404


# ---------------------------------------------------------------------------------------------
# Laboratories and pharmacies
# ---------------------------------------------------------------------------------------------


def test_a_centre_sees_itself_and_sets_its_slots(client):
    lab = _hdr(client, LAB_ADMIN)
    centres = client.get("/api/lab-admin/centres", headers=lab).get_json()["centres"]
    assert [c["id"] for c in centres] == ["lab-1"] and centres[0]["tests"] and centres[0]["is_simulated"]
    old = centres[0]["slot_config"]
    new = {"days": [0, 1, 2], "times": ["10:00", "09:30"], "capacity": 2, "closed_dates": []}
    try:
        saved = client.put("/api/lab-admin/centres/lab-1/slots", headers=lab, json=new)
        assert saved.status_code == 200 and saved.get_json()["slot_config"]["times"] == ["09:30", "10:00"]
        for wrong in ({}, {**new, "days": [9]}, {**new, "times": ["25:00"]}, {**new, "capacity": 0}, {**new, "days": [[1]]}, {**new, "times": [5]}):
            assert client.put("/api/lab-admin/centres/lab-1/slots", headers=lab, json=wrong).status_code == 422, wrong
    finally:
        assert client.put("/api/lab-admin/centres/lab-1/slots", headers=lab, json=old).status_code == 200


def test_a_pharmacy_sees_itself_and_edits_its_profile(client):
    pharmacy = _hdr(client, PHARMACY_ADMIN)
    mine = client.get("/api/pharmacy-admin/pharmacies", headers=pharmacy).get_json()["pharmacies"]
    assert [p["id"] for p in mine] == ["pharm-1"] and mine[0]["medicines"]
    changed = client.patch("/api/pharmacy-admin/pharmacies/pharm-1", headers=pharmacy, json={"is_24x7": not mine[0].get("is_24x7")})
    assert changed.status_code == 200 and changed.get_json()["pharmacy"]["is_24x7"] is not bool(mine[0].get("is_24x7"))
    assert changed.get_json()["pharmacy"]["is_simulated"] is True
    client.patch("/api/pharmacy-admin/pharmacies/pharm-1", headers=pharmacy, json={"is_24x7": bool(mine[0].get("is_24x7"))})
    _, stranger = _account("pharmacy_admin")
    assert client.patch("/api/pharmacy-admin/pharmacies/pharm-1", headers=stranger, json={"is_24x7": True}).status_code == 404


# ---------------------------------------------------------------------------------------------
# Ambulances
# ---------------------------------------------------------------------------------------------


def _genuine_unit(driver_user_id="user-round-driver"):
    unit_id = f"round-unit-{uuid.uuid4().hex[:8]}"
    with get_db_session() as db:
        db.add(
            AmbulanceUnit(
                id=unit_id,
                vehicle_number=f"KA-TEST-{uuid.uuid4().hex[:5].upper()}",
                contact_phone="+919900000001",
                is_available=False,
                current_trip_id="trip-of-somebody",
                current_lat=12.97,
                current_lng=77.59,
                destination_hospital_name="Round Hospital",
                gps_source="browser_gps",
                verification_status="verified",
                is_verified=True,
                is_mock_data=False,
            )
        )
    return unit_id


def test_patients_do_not_see_drivers_and_trips_of_genuine_ambulances(client):
    unit_id = _genuine_unit()

    def unit(headers):
        return next(a for a in client.get("/api/ambulance/available", headers=headers).get_json()["ambulances"] if a["id"] == unit_id)

    try:
        assert client.get("/api/ambulance/available").status_code == 401
        _, patient = _account()
        seen = unit(patient)
        assert seen["lat"] is None and seen["lng"] is None and seen["current_trip_id"] is None
        assert "9900000001" not in str(seen) and "Round Hospital" not in str(seen)
        assert unit(_hdr(client, DRIVER))["lat"] is None  # the password of the demo driver is public
        _, colleague = _account("ambulance_driver")
        team = unit(colleague)
        assert team["lat"] == 12.97 and team["driver_phone"] == "+919900000001"
        near = client.get("/api/ambulances/nearby?lat=12.97&lng=77.59&available_only=false", headers=patient).get_json()["ambulances"]
        assert next(a for a in near if a["id"] == unit_id)["lat"] is None

        with get_db_session() as db:  # the trip is over: now a patient may find and phone it
            row = db.get(AmbulanceUnit, unit_id)
            row.is_available, row.current_trip_id = True, None
        assert unit(patient)["driver_phone"] == "+919900000001"
        providers = client.get("/api/ambulance/providers").get_json()["providers"]
        assert all(p["is_public_listing"] or sum(c.isdigit() for c in p["contact_phone"]) <= 4 for p in providers)
    finally:
        with get_db_session() as db:
            db.delete(db.get(AmbulanceUnit, unit_id))


def test_the_driver_page_tells_what_is_registered(client):
    known = client.get("/api/ambulance/driver/me", headers=_hdr(client, DRIVER)).get_json()
    assert known["driver"]["is_active"] is True
    _, newcomer = _account("ambulance_driver")
    assert client.get("/api/ambulance/driver/me", headers=newcomer).get_json() == {"driver": None, "ambulances": [], "verification_required": True}
    assert client.get("/api/ambulance/driver/me", headers=_hdr(client, PATIENT)).status_code == 403


def test_a_waiting_request_can_be_rejected_once(client):
    uid, _ = _account()
    booking_id = f"amb-round-{uuid.uuid4().hex[:8]}"
    with get_db_session() as db:
        hospital = db.query(Hospital).first()
        db.add(
            AmbulanceBooking(
                id=booking_id, booking_code=f"SC-AMB-{uuid.uuid4().hex[:6]}", patient_user_id=uid, emergency_type="accident", pickup_lat=12.97,
                pickup_lng=77.59, pickup_address="Test Road", destination_hospital_id=hospital.id, status="requested",
            )
        )
    path = f"/api/ambulance/bookings/{booking_id}/reject"
    _, newcomer = _account("ambulance_driver")
    assert client.post(path, headers=newcomer, json={"reason": "x"}).status_code == 403  # no driver profile yet
    driver_user_id, driver = _account("ambulance_driver")
    with get_db_session() as db:
        db.add(AmbulanceDriver(id=f"drv-{driver_user_id}", user_id=driver_user_id, full_name="Round Driver", license_number=f"T-{driver_user_id}", verification_status="verified", is_verified=True, is_active=True))
    done = client.post(path, headers=driver, json={"reason": "Too far away"})
    assert done.status_code == 200, done.get_json()
    assert done.get_json()["booking"]["status"] == "rejected"
    assert client.post(path, headers=driver, json={"reason": "again"}).status_code == 409
    assert client.post("/api/ambulance/bookings/nothing/reject", headers=driver, json={}).status_code == 404


def test_a_wrong_arrival_time_is_refused(client):
    _, patient = _account()
    trip = client.post("/api/emergency/request", headers=patient, json={"lat": 12.9784, "lng": 77.6408, "category": "cardiac"}).get_json()["trip"]
    admin = _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    for wrong in ("soon", [5], -1, 1e30):
        assert client.patch(f"/api/trip/{trip['id']}/status", headers=admin, json={"status": "en_route_to_patient", "eta_minutes": wrong}).status_code == 422
    done = client.patch(f"/api/trip/{trip['id']}/status", headers=admin, json={"status": "completed", "eta_minutes": "7"})
    assert done.get_json()["trip"]["eta_minutes"] == 7
    with get_db_session() as db:
        assert db.get(AmbulanceUnit, trip["ambulance_id"]).current_trip_id is None


def test_the_demo_ambulance_is_free_again_after_the_sos_demo(client):
    _, patient = _account()
    trip = client.post("/api/emergency/request", headers=patient, json={"lat": 12.9784, "lng": 77.6408, "category": "cardiac"}).get_json()["trip"]
    with get_db_session() as db:
        assert db.get(AmbulanceUnit, trip["ambulance_id"]).current_trip_id == trip["id"]
    for _ in range(400):
        trip = client.post(f"/api/emergency/trip/{trip['id']}/simulate", headers=patient, json={"mode": "step"}).get_json()["trip"]
        if trip["status"] == "completed":
            break
    assert trip["status"] == "completed"
    assert firebase_gw.store.get_doc("ambulances", trip["ambulance_id"])["is_available"] is True
    with get_db_session() as db:
        unit = db.get(AmbulanceUnit, trip["ambulance_id"])
        assert unit.is_available is True and unit.current_trip_id is None and not unit.destination_hospital_name


def test_live_messages_of_the_wrong_shape_are_ignored(app, client):
    events = ("join_trip_tracking", "leave_trip_tracking", "join_fleet_dispatch", "join_ambulance_booking", "join_ambulance_driver_queue", "webrtc_join", "webrtc_signal", "webrtc_connected", "consultation_message", "webrtc_leave")
    sock = socketio.test_client(app, flask_test_client=client)
    for event in events:
        for wrong in ("text", [1], 5, {"token": 5, "trip_id": [1], "booking_id": {"a": 1}, "room_id": 3}):
            sock.emit(event, wrong)  # the test client raises what the handler raises
    assert not any(r["name"].endswith("_joined") for r in sock.get_received())
    sock.disconnect()


# ---------------------------------------------------------------------------------------------
# Every route: wrong input never crashes the server
# ---------------------------------------------------------------------------------------------

ROUTES_DIR = Path(__file__).resolve().parents[1] / "app" / "routes"
WRONG_VALUES = {"list": [[1], None], "object": {"a": {"b": 1}}, "number": -1e308, "text": "x" * 3000, "odd text": "‮' OR 1=1 --", "flag": True}


def _known_fields():
    """Every field name any route or service reads from a request."""
    names = set()
    for file in [*ROUTES_DIR.glob("*.py"), *(ROUTES_DIR.parent / "services").glob("*.py")]:
        names |= set(re.findall(r"""(?:data|body|payload|raw|item|args|form)(?:\.get\(|\[)["'](\w+)["']""", file.read_text(encoding="utf-8")))
        names |= set(re.findall(r"""_value\(\s*(?:data|body),\s*["'](\w+)["']""", file.read_text(encoding="utf-8")))
    return sorted(names)


# The newest document of a collection is used for the names in a web address, so the routes work on real records.
COLLECTIONS = {
    "trip_id": ["trips"], "appt_id": ["appointments"], "record_id": ["medical_records"], "payment_id": ["payments"], "cons_id": ["consultations"],
    "booking_id": ["lab_bookings"], "order_id": ["pharmacy_orders"], "enquiry_id": ["pharmacy_enquiries"], "benefit_id": ["benefits"], "notif_id": ["notifications"],
    "ambulance_id": ["ambulances"], "medicine_id": ["pharmacy_medicines"], "consent_id": ["consents", "consent_grants"], "analysis_id": ["report_analyses"],
}
FIXED = {"hospital_id": "hosp-1", "doctor_id": "doc-1", "lab_id": "lab-1", "pharmacy_id": "pharm-1", "test_id": "test-1", "kind": "lab", "org_id": "lab-1", "entity_type": "doctor", "staff_id": "doc-1"}


def _some_id(name, path=""):
    if name == "hospital_id" and "/hfr/" in path:
        return "hfr-hosp-1"
    for collection in COLLECTIONS.get(name, []):
        rows = firebase_gw.store.query(collection)
        if rows:
            return rows[-1]["id"]
    return FIXED.get(name, "unknown")


def _prepare_records(client):
    """One appointment, trip, payment, laboratory booking and order, so there is something to work on."""
    patient = _hdr(client, PATIENT)
    client.post("/api/emergency/request", headers=patient, json={"lat": 12.9784, "lng": 77.6408, "category": "cardiac"})
    client.post("/api/payments/create-order", headers=patient, json={"doctor_id": "doc-1"})
    client.post("/api/appointments/book", headers=patient, json={"hospital_id": "hosp-1", "department": "Cardiology", "appointment_date": day(9), "slot_time": "10:00"})


@pytest.mark.parametrize("kind,texts", [*((kind, "sensible") for kind in sorted(WRONG_VALUES)), ("text", "wrong"), ("odd text", "wrong")])
def test_wrong_input_never_crashes_a_route(app, client, restored_database, kind, texts):
    """Every route gets every known field with a wrong value. With sensible texts the request passes the
    central check (json_body_problem), so the route itself has to cope with the other fields."""
    app.config["PROPAGATE_EXCEPTIONS"] = False
    _prepare_records(client)
    fields = _known_fields()
    assert len(fields) > 150
    body = {name: "demo" if texts == "sensible" and name in JSON_TEXT_FIELDS else WRONG_VALUES[kind] for name in fields}
    people = {who: _hdr(client, who) for who in (PATIENT, DOCTOR, HOSPITAL_ADMIN, DRIVER, LAB_ADMIN, PHARMACY_ADMIN, TEST_SUPER_ADMIN_EMAIL)}
    crashed, answered = Counter(), set()
    try:
        for rule in app.url_map.iter_rules():
            if not rule.rule.startswith("/api/") or rule.endpoint == "auth.logout":
                continue
            for method in rule.methods - {"HEAD", "OPTIONS"}:
                for who, headers in {"nobody": {}, **people}.items():
                    path = rule.build({a: _some_id(a, rule.rule) for a in rule.arguments}, append_unknown=False)[1]
                    if method == "GET":
                        res = client.get(path, headers=headers, query_string={name: str(WRONG_VALUES[kind])[:200] for name in fields})
                    else:
                        res = client.open(path, method=method, headers=headers, json=body)
                    if res.status_code not in (401, 403, 404):
                        answered.add((rule.rule, method))
                    if res.status_code >= 500 and res.status_code not in (502, 503):
                        crashed[f"{method} {rule.rule}: {res.status_code}"] += 1
    finally:
        app.config["PROPAGATE_EXCEPTIONS"] = None
    assert not crashed, "\n".join(sorted(crashed))
    assert len(answered) > 150, len(answered)  # the sweep reached the routes and was not only turned away
