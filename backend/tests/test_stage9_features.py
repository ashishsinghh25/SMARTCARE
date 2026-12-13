"""Stage 9: online consultations, emergency QR ID, blood donors, insurance, offers, reminders, ABHA and hospital claims.

Uses the throw-away test database (conftest.py). All people, numbers and policies are fictional.
"""
import base64
import hashlib
import hmac
import json
import time
import uuid
from datetime import date, datetime, timedelta

import pytest

from app import socketio
from app.config.settings import settings
from app.db.models import Hospital
from app.db.session import get_db_session
from app.models.schemas import DATA_SIMULATED
from app.services import consultation_service, integration_health, integration_status, reminder_service
from app.services.firebase_service import firebase_gw
from app.services.partner_service import INDIA_TZ
from app.services.user_service import get_user, update_user
from conftest import TEST_PASSWORD, TEST_SUPER_ADMIN_EMAIL, day

PATIENT, DOCTOR, HOSPITAL = "demo.patient@example.org", "demo.doctor@example.org", "demo.hospital@example.org"
DRIVER, LAB, PHARMACY = "demo.driver@example.org", "demo.lab@example.org", "demo.pharmacy@example.org"
store = firebase_gw.store


def _token(client, identifier, password=TEST_PASSWORD):
    res = client.post("/api/auth/login", json={"identifier": identifier, "password": password})
    assert res.status_code == 200, res.get_json()
    return res.get_json()["access_token"]


def _hdr(client, identifier):
    return {"Authorization": f"Bearer {_token(client, identifier)}"}


def _register(client, role="patient", **extra):
    body = {"role": role, "full_name": f"Stage9 {role}", "email": f"s9-{uuid.uuid4().hex[:10]}@example.org", "password": "Stage9-Password-1", **extra}
    res = client.post("/api/auth/register", json=body)
    assert res.status_code == 201, res.get_json()
    return res.get_json()["user"]["id"], {"Authorization": f"Bearer {res.get_json()['access_token']}"}


def _real_doctor(client, **extra):
    """A doctor account that is not a demo account, verified as a Super Admin would do it."""
    uid, hdr = _register(client, "doctor", speciality="General Medicine", consultation_fee=0, **extra)
    profile = store.query("doctor_profiles", [("user_id", "==", uid)])[0]
    store.set_doc("doctor_profiles", profile["id"], {"is_verified": True, "verification_status": "verified"}, merge=True)
    update_user(uid, {"verification_status": "verified", "is_verified": True})
    return uid, hdr, profile["id"]


_next_day = iter(range(40, 400))


def _visit(client, hdr, doctor_id="doc-1", visit_type="online", when=None, slot="10:00"):
    """A booked appointment (paid in test mode when the doctor takes a fee)."""
    body = {"doctor_id": doctor_id, "appointment_date": when or day(next(_next_day)), "slot_time": slot, "visit_type": visit_type}
    fee = float(store.get_doc("doctor_profiles", doctor_id)["consultation_fee"])
    if fee:
        pay = client.post("/api/payments/create-order", headers=hdr, json={"amount_inr": fee, "doctor_id": doctor_id}).get_json()["payment"]
        client.post("/api/payments/verify", headers=hdr, json={"payment_id": pay["id"], "razorpay_order_id": pay["razorpay_order_id"], "razorpay_payment_id": "pay_test_1", "razorpay_signature": "test_verified_sig"})
        body["payment_id"] = pay["id"]
    res = client.post("/api/appointments/book", headers=hdr, json=body)
    assert res.status_code == 201, res.get_json()
    return res.get_json()["appointment"]


def _open(client, hdr, appt_id):
    return client.post("/api/consultations/create", headers=hdr, json={"appointment_id": appt_id})


class _Socket:
    def __init__(self, app, client, hdr):
        self.sock = socketio.test_client(app, flask_test_client=client)
        self.token = hdr["Authorization"].split()[1]
        self.seen = []

    def emit(self, name, **data):
        self.sock.emit(name, data)
        return self

    def join(self, room):
        return self.emit("webrtc_join", token=self.token, room_id=room)

    def events(self, name):
        """Every event of this name since the last call for any name that returned it."""
        self.seen += self.sock.get_received()
        found = [e["args"][0] for e in self.seen if e["name"] == name]
        self.seen = [e for e in self.seen if e["name"] != name]
        return found


# ---------------------------------------------------------------------------------------------
# Booking checks that online visits depend on
# ---------------------------------------------------------------------------------------------


def test_bookings_need_a_future_time_and_an_offered_kind_of_visit(client):
    hdr = _hdr(client, PATIENT)
    base = {"doctor_id": "doc-1", "slot_time": "10:00"}
    assert client.post("/api/appointments/reserve", headers=hdr, json={**base, "appointment_date": day(-2)}).status_code == 422
    assert client.post("/api/appointments/reserve", headers=hdr, json={**base, "appointment_date": "soon"}).status_code == 422
    assert client.post("/api/appointments/reserve", headers=hdr, json={"doctor_id": "doc-1", "slot_time": "25:99", "appointment_date": day(5)}).status_code == 422
    odd = client.post("/api/appointments/book", headers=hdr, json={**base, "appointment_date": day(5), "visit_type": "hologram"})
    assert odd.status_code == 422
    # A hospital desk has no camera.
    desk = client.post("/api/appointments/book", headers=hdr, json={"hospital_id": "hosp-3", "department": "Stage9 Desk", "appointment_date": day(5), "slot_time": "10:00", "visit_type": "online"})
    assert desk.status_code == 422 and "hospital" in desk.get_json()["error"]
    _, _, doctor_id = _real_doctor(client, online_enabled=False)
    off = client.post("/api/appointments/book", headers=hdr, json={"doctor_id": doctor_id, "appointment_date": day(5), "slot_time": "10:00", "visit_type": "online"})
    assert off.status_code == 422


# ---------------------------------------------------------------------------------------------
# Online consultations
# ---------------------------------------------------------------------------------------------


def test_patient_and_doctor_get_the_same_room(client):
    p, d = _hdr(client, PATIENT), _hdr(client, DOCTOR)
    appt = _visit(client, p)
    first, second = _open(client, p, appt["id"]), _open(client, d, appt["id"])
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.get_json()["consultation"]["id"] == second.get_json()["consultation"]["id"]
    assert first.get_json()["consultation"]["role"] == "patient" and second.get_json()["consultation"]["role"] == "doctor"
    assert "room_token" not in first.get_json()["consultation"]
    visits = client.get("/api/consultations", headers=d).get_json()["visits"]
    mine = next(v for v in visits if v["appointment_id"] == appt["id"])
    assert mine["can_enter"] and mine["session"]["status"] == "waiting"


def test_only_the_two_participants_may_use_a_room(app, client):
    p = _hdr(client, PATIENT)
    cons = _open(client, p, _visit(client, p)["id"]).get_json()["consultation"]
    _, stranger = _register(client)
    admin = _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    for hdr in (stranger, admin):
        assert _open(client, hdr, cons["appointment_id"]).status_code == 403
        assert client.get(f"/api/consultations/{cons['id']}/join", headers=hdr).status_code == 403
        assert client.post(f"/api/consultations/{cons['id']}/end", headers=hdr).status_code == 403
        sock = _Socket(app, client, hdr).join(cons["room_id"])
        assert sock.events("webrtc_error")[0]["error_code"] == "FORBIDDEN_OWNERSHIP"
        assert not sock.events("consultation_state")
        sock.sock.disconnect()
        assert cons["id"] not in [s["id"] for s in client.get("/api/consultations", headers=hdr).get_json()["history"]]


def test_no_room_for_hospital_visits_or_closed_appointments(client):
    p, d = _hdr(client, PATIENT), _hdr(client, DOCTOR)
    at_hospital = _visit(client, p, visit_type="in_person")
    assert _open(client, p, at_hospital["id"]).get_json()["error_code"] == "NOT_AN_ONLINE_VISIT"
    refused = _visit(client, p)
    client.patch(f"/api/appointments/{refused['id']}/respond", headers=d, json={"action": "reject", "reason": "on leave"})
    assert _open(client, p, refused["id"]).get_json()["error_code"] == "APPOINTMENT_NOT_ACTIVE"


def test_the_demo_doctor_never_gets_the_camera_of_a_real_person(app, client):
    uid, hdr = _register(client)
    appt = _visit(client, hdr)  # a real account books the demo doctor
    res = _open(client, hdr, appt["id"])
    assert res.status_code == 403 and res.get_json()["error_code"] == "DEMO_ORGANISATION_PRIVACY"
    assert _open(client, _hdr(client, DOCTOR), appt["id"]).status_code == 403
    # Even if a room existed from before this rule, nobody can enter it.
    store.set_doc("consultations", "cons-old", {"id": "cons-old", "appointment_id": appt["id"], "patient_user_id": uid, "doctor_user_id": "user-doctor-1", "doctor_id": "doc-1", "room_id": "webrtc-cons-old", "status": "ready"})
    sock = _Socket(app, client, _hdr(client, DOCTOR)).join("webrtc-cons-old")
    assert sock.events("webrtc_error")[0]["error_code"] == "DEMO_ORGANISATION_PRIVACY"
    sock.sock.disconnect()


def test_real_visits_open_shortly_before_and_close_after(client, monkeypatch):
    _, patient = _register(client)
    _, doctor, doctor_id = _real_doctor(client)
    appt = _visit(client, patient, doctor_id)
    start = datetime.strptime(f"{appt['appointment_date']} 10:00", "%Y-%m-%d %H:%M").replace(tzinfo=INDIA_TZ)

    def at(minutes):
        monkeypatch.setattr(consultation_service, "india_now", lambda: start + timedelta(minutes=minutes))

    at(-16)
    early = _open(client, patient, appt["id"])
    assert early.status_code == 409 and early.get_json()["error_code"] == "TOO_EARLY" and early.get_json()["opens_at"]
    view = next(v for v in client.get("/api/consultations", headers=patient).get_json()["visits"] if v["appointment_id"] == appt["id"])
    assert view["can_enter"] is False and "15 minutes" in view["reason"]
    at(-15)
    assert _open(client, patient, appt["id"]).status_code == 201
    at(241)
    assert _open(client, doctor, appt["id"]).get_json()["error_code"] == "VISIT_OVER"
    assert not [v for v in client.get("/api/consultations", headers=patient).get_json()["visits"] if v["appointment_id"] == appt["id"]]


def test_an_unverified_doctor_cannot_enter(client):
    _, patient = _register(client)
    uid, doctor, doctor_id = _real_doctor(client)
    appt = _visit(client, patient, doctor_id)
    update_user(uid, {"verification_status": "pending_verification", "is_verified": False})
    assert _open(client, doctor, appt["id"]).get_json()["error_code"] == "VERIFICATION_REQUIRED"


def test_waiting_room_call_and_secure_ending(app, client):
    integration_health.reset()
    p_hdr, d_hdr = _hdr(client, PATIENT), _hdr(client, DOCTOR)
    cons = _open(client, p_hdr, _visit(client, p_hdr)["id"]).get_json()["consultation"]
    room, url = cons["room_id"], f"/api/consultations/{cons['id']}"
    # The doctor cannot start while nobody is waiting, and a patient can never start.
    assert client.post(f"{url}/start", headers=d_hdr).get_json()["error_code"] == "PATIENT_NOT_PRESENT"
    assert client.post(f"{url}/start", headers=p_hdr).status_code == 403

    patient = _Socket(app, client, p_hdr).join(room)
    state = patient.events("consultation_state")[-1]
    assert state["status"] == "waiting" and state["people"]["patient"] and not state["people"]["doctor"]
    told = [n for n in store.query("notifications", [("user_id", "==", "user-doctor-1")]) if n.get("resource_id") == cons["appointment_id"] and n["category"] == "consultation"]
    assert len(told) == 1

    doctor = _Socket(app, client, d_hdr).join(room)
    assert patient.events("consultation_state")[-1]["people"]["doctor"]
    # In the waiting room no connection data passes.
    doctor.emit("webrtc_signal", room_id=room, type="offer", sdp="v=0", call_id="1")
    assert doctor.events("webrtc_error")[0]["error_code"] == "NOT_STARTED"
    assert not patient.events("webrtc_signal")

    assert client.post(f"{url}/start", headers=d_hdr).status_code == 200
    assert patient.events("consultation_state")[-1]["status"] == "in_progress"
    doctor.emit("webrtc_signal", room_id=room, type="offer", sdp="v=0", call_id="1", token="secret-token", extra="x")
    offer = patient.events("webrtc_signal")[0]
    assert offer == {"room_id": room, "type": "offer", "sdp": "v=0", "call_id": "1", "from": "doctor"}
    assert not doctor.events("webrtc_signal")  # never back to the sender
    patient.emit("webrtc_signal", room_id=room, type="candidate", candidate={"candidate": "c"}, call_id="1")
    assert doctor.events("webrtc_signal")[0]["candidate"] == {"candidate": "c"}
    for bad in ({"type": "shutdown"}, {"type": "offer", "sdp": "x" * 70_000}, {"type": "candidate", "candidate": "text"}):
        doctor.emit("webrtc_signal", room_id=room, **bad)
        assert doctor.events("webrtc_error")
    assert not patient.events("webrtc_signal")

    # Video counts as LIVE only after both sides say that the call works.
    patient.emit("webrtc_connected", room_id=room)
    patient.emit("webrtc_connected", room_id=room)
    assert integration_health.last("video") is None
    doctor.emit("webrtc_connected", room_id=room)
    assert integration_health.last("video")["ok"] is True
    assert store.get_doc("consultations", cons["id"])["connected_at"]

    # The patient loses the connection and comes back: the new connection has a new number.
    before = doctor.events("consultation_state")[-1]["people"]["patient"]
    patient.sock.disconnect()
    assert doctor.events("consultation_state")[-1]["people"]["patient"] == 0
    patient = _Socket(app, client, p_hdr).join(room)
    assert doctor.events("consultation_state")[-1]["people"]["patient"] not in (0, before)

    assert client.post(f"{url}/end", headers=d_hdr).get_json()["consultation"]["status"] == "completed"
    assert patient.events("consultation_ended")[0]["by"] == "doctor"
    patient.emit("webrtc_signal", room_id=room, type="offer", sdp="v=0")
    assert patient.events("webrtc_error")[0]["error_code"] == "JOIN_FIRST"
    patient.join(room)
    assert patient.events("webrtc_error")[0]["error_code"] == "CONSULTATION_ENDED"
    assert client.get(f"{url}/join", headers=p_hdr).status_code == 409

    # Only the doctor can open the visit again, and it is a new room.
    assert _open(client, p_hdr, cons["appointment_id"]).get_json()["error_code"] == "CONSULTATION_ENDED"
    again = _open(client, d_hdr, cons["appointment_id"])
    assert again.status_code == 201 and again.get_json()["consultation"]["room_id"] != room
    history = client.get("/api/consultations", headers=p_hdr).get_json()["history"]
    old = next(h for h in history if h["id"] == cons["id"])
    assert old["ended_by"] == "doctor" and old["minutes"] >= 1 and old["doctor_name"]
    for s in (patient, doctor):
        s.sock.disconnect()


def test_messages_are_passed_on_but_never_stored(app, client):
    p_hdr, d_hdr = _hdr(client, PATIENT), _hdr(client, DOCTOR)
    cons = _open(client, p_hdr, _visit(client, p_hdr)["id"]).get_json()["consultation"]
    patient, doctor = _Socket(app, client, p_hdr).join(cons["room_id"]), _Socket(app, client, d_hdr).join(cons["room_id"])
    secret = f"private-{uuid.uuid4().hex}"
    patient.emit("consultation_message", room_id=cons["room_id"], text=secret)
    got = doctor.events("consultation_message")
    assert got[0]["text"] == secret and got[0]["from"] == "patient"
    for bad in ("", "x" * 1001):
        patient.emit("consultation_message", room_id=cons["room_id"], text=bad)
        assert patient.events("webrtc_error")[0]["error_code"] == "MESSAGE_LENGTH"
    for name in store.collection_names():
        assert secret not in json.dumps(store.query(name)), name
    outsider = _Socket(app, client, _register(client)[1])
    outsider.emit("consultation_message", room_id=cons["room_id"], text="hello")
    assert outsider.events("webrtc_error")[0]["error_code"] == "JOIN_FIRST" and not doctor.events("consultation_message")
    for s in (patient, doctor, outsider):
        s.sock.disconnect()


def test_a_second_window_replaces_the_first(app, client):
    p_hdr = _hdr(client, PATIENT)
    cons = _open(client, p_hdr, _visit(client, p_hdr)["id"]).get_json()["consultation"]
    first = _Socket(app, client, p_hdr).join(cons["room_id"])
    second = _Socket(app, client, p_hdr).join(cons["room_id"])
    assert first.events("consultation_replaced")
    first.emit("consultation_message", room_id=cons["room_id"], text="still here?")
    assert first.events("webrtc_error")[0]["error_code"] == "JOIN_FIRST"
    first.sock.disconnect()  # closing the old window must not remove the new one
    assert consultation_service.presence.people(cons["room_id"])["patient"]
    second.sock.disconnect()


def test_cancelling_the_appointment_closes_the_room(app, client):
    p_hdr = _hdr(client, PATIENT)
    appt = _visit(client, p_hdr)
    cons = _open(client, p_hdr, appt["id"]).get_json()["consultation"]
    patient = _Socket(app, client, p_hdr).join(cons["room_id"])
    assert client.patch(f"/api/appointments/{appt['id']}/cancel", headers=p_hdr).status_code == 200
    assert patient.events("consultation_ended")[0]["by"] == "appointment"
    assert store.get_doc("consultations", cons["id"])["status"] == "completed"
    patient.sock.disconnect()


def test_callback_number_is_shown_only_while_the_room_is_open(client):
    p_hdr, d_hdr = _hdr(client, PATIENT), _hdr(client, DOCTOR)
    cons = _open(client, p_hdr, _visit(client, p_hdr)["id"]).get_json()["consultation"]
    url = f"/api/consultations/{cons['id']}"
    assert client.get(f"{url}/join", headers=d_hdr).get_json()["consultation"]["callback_phone"] is None
    assert client.put(f"{url}/callback", headers=p_hdr, json={"allowed": True, "phone": "call me"}).status_code == 422
    assert client.put(f"{url}/callback", headers=d_hdr, json={"allowed": True, "phone": "12345678"}).status_code == 403
    client.put(f"{url}/callback", headers=p_hdr, json={"allowed": True, "phone": "00000 12345"})
    assert client.get(f"{url}/join", headers=d_hdr).get_json()["consultation"]["callback_phone"] == "00000 12345"
    ended = client.post(f"{url}/end", headers=d_hdr).get_json()["consultation"]
    assert "callback_phone" not in ended and store.get_doc("consultations", cons["id"])["callback_phone"] is None


def test_relay_server_is_reported_honestly(client, monkeypatch):
    p_hdr = _hdr(client, PATIENT)
    cons = _open(client, p_hdr, _visit(client, p_hdr)["id"]).get_json()["consultation"]
    integration_health.reset()

    def joined():
        return client.get(f"/api/consultations/{cons['id']}/join", headers=p_hdr).get_json()

    def status():
        return next(i for i in integration_status.integration_list() if i["key"] == "video")["status"]

    monkeypatch.setattr(settings, "WEBRTC_TURN_URL", "")
    assert joined()["video"]["status"] == "NOT_CONFIGURED" and len(joined()["ice_servers"]) == 1 and status() == "NOT_CONFIGURED"
    # An address without a password is not a working relay.
    monkeypatch.setattr(settings, "WEBRTC_TURN_URL", "turn:relay.example.org:3478")
    assert joined()["video"]["status"] == "NOT_CONFIGURED" and status() == "NOT_CONFIGURED"
    monkeypatch.setattr(settings, "WEBRTC_TURN_USERNAME", "u")
    monkeypatch.setattr(settings, "WEBRTC_TURN_PASSWORD", "p")
    assert joined()["ice_servers"][1] == {"urls": ["turn:relay.example.org:3478"], "username": "u", "credential": "p"}
    assert status() == "DEMO"  # set up, but no call has connected yet
    monkeypatch.setattr(settings, "WEBRTC_TURN_SECRET", "shared-relay-secret")
    reply = joined()
    relay = reply["ice_servers"][1]
    expected = base64.b64encode(hmac.new(b"shared-relay-secret", relay["username"].encode(), hashlib.sha1).digest()).decode()
    assert relay["credential"] == expected and int(relay["username"].split(":")[0]) > time.time() + 3600
    assert "shared-relay-secret" not in json.dumps(reply)


def test_prescriptions_are_checked(client):
    p_hdr, d_hdr = _hdr(client, PATIENT), _hdr(client, DOCTOR)
    _visit(client, p_hdr)
    base = {"patient_user_id": "user-patient-1"}
    for bad in ([], [{"dose": "1"}], ["text"], [{"name": "x" * 301}], [{"name": "a"}] * 31, [{"name": {"a": 1}}]):
        assert client.post("/api/prescriptions/create", headers=d_hdr, json={**base, "medications": bad}).status_code == 422, bad
    ok = client.post("/api/prescriptions/create", headers=d_hdr, json={**base, "medications": [{"name": "DEMO Paracetamol", "dosage": "500 mg"}], "diagnosis_summary": "Fever"})
    assert ok.status_code == 201 and ok.get_json()["prescription"]["medications"][0]["dosage"] == "500 mg"


# ---------------------------------------------------------------------------------------------
# Emergency QR ID
# ---------------------------------------------------------------------------------------------


def _lookup(client, hdr, token):
    return client.post("/api/patients/emergency-id/lookup", headers=hdr, json={"token": token})


def test_emergency_code_works_from_the_start_and_shows_only_chosen_details(client):
    uid, hdr = _register(client, blood_group="B+", allergies=["Penicillin"], medical_history="PRIVATE-HISTORY")
    client.put("/api/patients/profile", headers=hdr, json={"existing_conditions": ["Asthma"], "emergency_contacts": [{"name": "Sister", "relation": "Family", "phone": "0000012345"}]})
    code = client.get("/api/patients/emergency-id", headers=hdr).get_json()["emergency_id"]
    assert code["enabled"] and not code["public_access"] and len(code["token"]) > 25
    _, responder, _ = _real_doctor(client)
    card = _lookup(client, responder, code["token"]).get_json()
    assert card["blood_group"] == "B+" and card["allergies"] == ["Penicillin"] and card["conditions"] == ["Asthma"]
    assert card["emergency_contacts"][0]["name"] == "Sister"
    assert "PRIVATE-HISTORY" not in json.dumps(card) and uid not in json.dumps(card)

    changed = client.put("/api/patients/emergency-id", headers=hdr, json={"share": {"conditions": False, "contacts": False}, "notes": "I wear contact lenses."}).get_json()["emergency_id"]
    assert changed["share"] == {"blood_group": True, "allergies": True, "conditions": False, "contacts": False}
    card = _lookup(client, responder, code["token"]).get_json()
    assert card["conditions"] == [] and card["critical_notes"] == "" and card["emergency_contacts"] == [] and card["notes"] == "I wear contact lenses."
    client.put("/api/patients/emergency-id", headers=hdr, json={"share": {"blood_group": False, "allergies": False}})
    card = _lookup(client, responder, code["token"]).get_json()
    assert card["blood_group"] is None and card["allergies"] == []
    assert client.put("/api/patients/emergency-id", headers=hdr, json={"notes": "x" * 301}).status_code == 422
    assert client.put("/api/patients/emergency-id", headers=hdr, json={"share": {"medical_history": True}}).status_code == 422

    # The patient hears about every look, and the code never reaches the audit log.
    assert any(n["category"] == "emergency_id" for n in store.query("notifications", [("user_id", "==", uid)]))
    assert code["token"] not in json.dumps(store.query("audit_logs"))


def test_emergency_code_can_be_renewed_and_switched_off(client):
    _, hdr = _register(client)
    _, responder, _ = _real_doctor(client)
    old = client.get("/api/patients/emergency-id", headers=hdr).get_json()["emergency_id"]["token"]
    new = client.post("/api/patients/emergency-id/regenerate", headers=hdr).get_json()["emergency_id"]["token"]
    assert new != old
    assert _lookup(client, responder, old).status_code == 404 and _lookup(client, responder, new).status_code == 200
    # Even if the old entry were switched on again, it is not the current code.
    store.set_doc("emergency_qr_tokens", old, {"is_active": True}, merge=True)
    assert _lookup(client, responder, old).status_code == 404
    client.put("/api/patients/emergency-id", headers=hdr, json={"enabled": False})
    assert _lookup(client, responder, new).status_code == 404
    assert client.get(f"/api/patients/emergency-qr/{new}", headers=responder).status_code == 404
    client.put("/api/patients/profile", headers=hdr, json={"emergency_qr_enabled": True})  # the older switch
    assert _lookup(client, responder, new).status_code == 200


def test_emergency_card_without_sign_in_needs_permission(client):
    _, hdr = _register(client, blood_group="O-")
    token = client.get("/api/patients/emergency-id", headers=hdr).get_json()["emergency_id"]["token"]
    closed = client.post("/api/patients/emergency-id/public", json={"token": token})
    assert closed.status_code == 403 and closed.get_json()["error_code"] == "SIGN_IN_REQUIRED" and "blood_group" not in closed.get_json()
    client.put("/api/patients/emergency-id", headers=hdr, json={"public_access": True})
    assert client.post("/api/patients/emergency-id/public", json={"token": token}).get_json()["blood_group"] == "O-"
    assert client.post("/api/patients/emergency-id/public", json={"token": "SC-QR-nothing"}).status_code == 404
    assert client.post("/api/patients/emergency-id/public", json={}).status_code == 404


def test_demo_staff_and_other_patients_cannot_open_a_real_card(client):
    _, hdr = _register(client, blood_group="A-")
    token = client.get("/api/patients/emergency-id", headers=hdr).get_json()["emergency_id"]["token"]
    denied = _lookup(client, _hdr(client, DOCTOR), token)  # anyone can sign in as the demo doctor
    assert denied.status_code == 403 and denied.get_json()["error_code"] == "DEMO_ORGANISATION_PRIVACY"
    assert _lookup(client, _register(client)[1], token).status_code == 403
    assert _lookup(client, hdr, token).status_code == 200  # own preview


# ---------------------------------------------------------------------------------------------
# Blood donors
# ---------------------------------------------------------------------------------------------


def _donor(client, hdr, city, group="O+", **extra):
    body = {"blood_group": group, "city": city, "pincode": "560001", "contact_phone": "0000099999", "is_available": True, "contact_consent": True, "is_adult": True, **extra}
    return client.put("/api/blood/donor-profile", headers=hdr, json=body)


def _ask(client, hdr, city, group="O+", **extra):
    body = {"blood_group": group, "city": city, "hospital_name": "Test Hospital", "needed_by": day(3), "contact_phone": "0000088888", **extra}
    return client.post("/api/blood/requests", headers=hdr, json=body)


def test_donor_registration_needs_agreement_and_valid_details(client):
    _, hdr = _register(client)
    assert _donor(client, hdr, "Testpur", contact_consent=False).status_code == 422
    assert _donor(client, hdr, "Testpur", is_adult=False).status_code == 422
    for bad in ({"group": "Z+"}, {"pincode": "12"}, {"contact_phone": "ring me"}, {"last_donation_date": day(2)}, {"city": ""}):
        args = {"city": "Testpur", **bad}
        assert _donor(client, hdr, **args).status_code == 422, bad
    assert client.get("/api/blood/donor-profile", headers=hdr).get_json()["donor"] is None
    assert _donor(client, hdr, "Testpur").status_code == 201
    assert _donor(client, hdr, "Testpur", group="A+").status_code == 200  # a change, not a second entry
    uid = client.get("/api/auth/profile", headers=hdr).get_json()["user"]["id"]
    assert len(store.query("blood_donors", [("user_id", "==", uid)])) == 1


def test_search_shows_only_available_donors_without_contact_details(client):
    city = f"City{uuid.uuid4().hex[:6]}"
    _, searcher = _register(client)
    people = {}
    for label, extra in {"ready": {}, "away": {"is_available": False}, "resting": {"last_donation_date": day(-30)}, "rested": {"last_donation_date": day(-121)}, "negative": {"group": "O-", "pincode": "560099"}}.items():
        uid, hdr = _register(client, full_name=f"Secret {label}")
        assert _donor(client, hdr, city, **extra).status_code == 201
        people[label] = store.query("blood_donors", [("user_id", "==", uid)])[0]["id"]

    def found(query):
        res = client.get(f"/api/blood/donors?city={city}{query}", headers=searcher).get_json()
        text = json.dumps(res)
        assert "Secret" not in text and "99999" not in text and "user_id" not in text
        return {d["donor_id"] for d in res["donors"]}

    assert found("") == {people["ready"], people["rested"], people["negative"]}
    assert found("&blood_group=O%2B") == {people["ready"], people["rested"]}
    assert found("&blood_group=O%2B&compatible=true") == {people["ready"], people["rested"], people["negative"]}
    assert found("&blood_group=O-&compatible=true") == {people["negative"]}  # O- can receive only O-
    assert found("&pincode=560099") == {people["negative"]}
    assert client.get("/api/blood/donors?blood_group=X", headers=searcher).status_code == 422
    assert client.get(f"/api/blood/donors?city={city}").status_code == 401
    # Demo accounts (public password) never see real donors, and real people never see demo donors.
    assert client.get(f"/api/blood/donors?city={city}", headers=_hdr(client, PATIENT)).get_json()["donors"] == []
    assert all(d["is_simulated"] for d in client.get("/api/blood/donors", headers=_hdr(client, PATIENT)).get_json()["donors"])
    assert not any(d["is_simulated"] for d in client.get("/api/blood/donors", headers=searcher).get_json()["donors"])


def test_contact_details_are_shared_only_after_the_donor_accepts(client):
    city = f"City{uuid.uuid4().hex[:6]}"
    _, asker = _register(client, full_name="Asking Person")
    _, donor = _register(client, full_name="Helping Donor")
    _, outsider = _register(client)
    _donor(client, donor, city)
    for bad in ({"units_needed": "many"}, {"units_needed": 50}, {"needed_by": day(-1)}, {"needed_by": day(60)}, {"hospital_name": ""}, {"contact_phone": ""}, {"group": ""}):
        assert _ask(client, asker, city, **bad).status_code == 422, bad
    assert _ask(client, asker, "Nowhere-town").get_json()["error_code"] == "NO_DONORS"
    req = _ask(client, asker, city, units_needed=2)
    assert req.status_code == 201, req.get_json()
    rid = req.get_json()["blood_request"]["id"]

    def mine():
        return next(r for r in client.get("/api/blood/requests", headers=asker).get_json()["mine"] if r["id"] == rid)

    def for_donor():
        return next(r for r in client.get("/api/blood/requests", headers=donor).get_json()["for_me"] if r["id"] == rid)

    assert mine()["counts"]["asked"] == 1 and mine()["donors"] == []
    assert "88888" not in json.dumps(for_donor()) and "Asking Person" not in json.dumps(for_donor())
    answer = f"/api/blood/requests/{rid}/answer"
    assert client.post(answer, headers=outsider, json={"action": "accept", "share_contact": True}).status_code == 404
    assert client.post(answer, headers=donor, json={"action": "accept"}).status_code == 422  # must agree to share
    assert mine()["donors"] == []
    assert client.post(answer, headers=donor, json={"action": "accept", "share_contact": True}).status_code == 200
    assert mine()["donors"] == [{"name": "Helping Donor", "phone": "0000099999", "blood_group": "O+", "city": city}]
    assert for_donor()["requester_name"] == "Asking Person" and for_donor()["requester_phone"] == "0000088888"
    # Taking it back hides everything again.
    assert client.post(answer, headers=donor, json={"action": "withdraw"}).status_code == 200
    assert mine()["donors"] == [] and "requester_phone" not in for_donor()
    client.post(answer, headers=donor, json={"action": "accept", "share_contact": True})
    assert client.post(f"/api/blood/requests/{rid}/close", headers=outsider, json={"outcome": "fulfilled"}).status_code == 404
    assert client.post(f"/api/blood/requests/{rid}/close", headers=asker, json={"outcome": "fulfilled"}).status_code == 200
    assert mine()["donors"] == [] and "requester_phone" not in for_donor()
    assert client.post(answer, headers=donor, json={"action": "withdraw"}).get_json()["error_code"] == "REQUEST_CLOSED"


def test_expired_requests_hide_contacts_and_leaving_removes_the_entry(client):
    city = f"City{uuid.uuid4().hex[:6]}"
    _, asker = _register(client)
    uid, donor = _register(client)
    _donor(client, donor, city)
    rid = _ask(client, asker, city).get_json()["blood_request"]["id"]
    client.post(f"/api/blood/requests/{rid}/answer", headers=donor, json={"action": "accept", "share_contact": True})
    store.set_doc("blood_requests", rid, {"needed_by": day(-1)}, merge=True)
    view = client.get("/api/blood/requests", headers=asker).get_json()["mine"][0]
    assert view["status"] == "expired" and view["donors"] == []
    store.set_doc("blood_requests", rid, {"needed_by": day(1)}, merge=True)
    assert client.delete("/api/blood/donor-profile", headers=donor).status_code == 200
    assert client.get("/api/blood/requests", headers=asker).get_json()["mine"][0]["donors"] == []
    assert store.query("blood_donors", [("user_id", "==", uid)]) == []


def test_demo_accounts_can_try_a_blood_request_among_themselves(client):
    res = _ask(client, _hdr(client, PATIENT), "Bengaluru")
    assert res.status_code == 201, res.get_json()
    rid = res.get_json()["blood_request"]["id"]
    asked = {a["donor_user_id"] for a in store.query("blood_request_answers", [("request_id", "==", rid)])}
    assert asked and all(get_user(u)["data_classification"] == DATA_SIMULATED for u in asked)
    assert "user-patient-1" not in asked  # nobody asks themselves


# ---------------------------------------------------------------------------------------------
# Insurance
# ---------------------------------------------------------------------------------------------


def test_insurance_holds_only_what_the_patient_typed(client):
    _, hdr = _register(client)
    assert client.post("/api/insurance/analyze", headers=hdr, json={"insurer_name": "X"}).status_code in (404, 405)  # invented summaries are gone
    added = client.post("/api/insurance/policies", headers=hdr, json={"insurer_name": "Example Insurer", "expiry_date": day(10), "sum_insured_inr": 500000})
    assert added.status_code == 201, added.get_json()
    policy = added.get_json()["policy"]
    assert policy["status"] == "ending_soon" and policy["days_left"] == 10 and policy["is_verified"] is False and policy["source"] == "entered_by_you"
    assert policy["coverage_notes"] == "" and policy["plan_name"] == ""  # nothing is made up
    for bad in ({"insurer_name": ""}, {"sum_insured_inr": -1}, {"sum_insured_inr": "lots"}, {"expiry_date": "soon"}, {"start_date": day(5), "expiry_date": day(1)}, {"policy_type": "magic"}, {"helpline_phone": "call"}):
        assert client.post("/api/insurance/policies", headers=hdr, json={"insurer_name": "A", **bad}).status_code == 422, bad
    changed = client.put(f"/api/insurance/policies/{policy['id']}", headers=hdr, json={"insurer_name": "Example Insurer", "expiry_date": day(-1)})
    assert changed.get_json()["policy"]["status"] == "ended"
    everything = client.get("/api/insurance", headers=hdr).get_json()
    assert "cannot confirm" in everything["notice"] and len(everything["claim_papers"]) >= 4


def test_insurance_is_private_and_documents_must_be_own(client):
    import io

    _, owner = _register(client)
    _, other = _register(client)
    rec = client.post("/api/records/upload", headers=owner, data={"file": (io.BytesIO(b"policy text"), "policy.txt"), "title": "Policy paper", "category": "insurance"}, content_type="multipart/form-data").get_json()["record"]
    body = {"insurer_name": "Example Insurer", "record_ids": [rec["id"]]}
    assert client.post("/api/insurance/policies", headers=other, json=body).status_code == 422
    policy = client.post("/api/insurance/policies", headers=owner, json=body).get_json()["policy"]
    assert policy["documents"] == [{"id": rec["id"], "title": "Policy paper"}]
    claim_body = {"policy_id": policy["id"], "claim_type": "cashless", "status": "submitted", "hospital_name": "Test Hospital", "amount_claimed_inr": 1000}
    assert client.post("/api/insurance/claims", headers=other, json=claim_body).status_code == 422
    claim = client.post("/api/insurance/claims", headers=owner, json=claim_body).get_json()["claim"]
    assert "patient_user_id" not in claim
    for method, url in (("put", f"/policies/{policy['id']}"), ("delete", f"/policies/{policy['id']}"), ("put", f"/claims/{claim['id']}"), ("delete", f"/claims/{claim['id']}")):
        assert getattr(client, method)(f"/api/insurance{url}", headers=other, json=body).status_code == 404
    assert client.get("/api/insurance", headers=other).get_json()["policies"] == []
    assert client.get("/api/insurance", headers=_hdr(client, DOCTOR)).status_code == 403
    assert client.delete(f"/api/insurance/policies/{policy['id']}", headers=owner).get_json()["error_code"] == "HAS_CLAIMS"
    assert client.put(f"/api/insurance/claims/{claim['id']}", headers=owner, json={**claim_body, "status": "guaranteed"}).status_code == 422
    assert client.put(f"/api/insurance/claims/{claim['id']}", headers=owner, json={**claim_body, "status": "paid"}).get_json()["claim"]["status"] == "paid"
    assert client.delete(f"/api/insurance/claims/{claim['id']}", headers=owner).status_code == 200
    assert client.delete(f"/api/insurance/policies/{policy['id']}", headers=owner).status_code == 200


# ---------------------------------------------------------------------------------------------
# Offers and wallet
# ---------------------------------------------------------------------------------------------


def test_only_the_provider_of_an_offer_can_accept_its_code(client):
    uid, patient = _register(client)
    claim = client.post("/api/benefits/claim", headers=patient, json={"benefit_id": "ben-1"})
    assert claim.status_code == 201
    assert client.post("/api/benefits/claim", headers=patient, json={"benefit_id": "ben-1"}).get_json()["error_code"] == "ALREADY_CLAIMED"
    code = claim.get_json()["claim"]["claim_code"]
    for wrong in (LAB, PHARMACY):
        res = client.post("/api/benefits/redeem", headers=_hdr(client, wrong), json={"claim_code": code})
        assert res.status_code == 403 and res.get_json()["error_code"] == "NOT_YOUR_OFFER"
    assert client.post("/api/benefits/redeem", headers=patient, json={"claim_code": code}).status_code == 403
    ok = client.post("/api/benefits/redeem", headers=_hdr(client, HOSPITAL), json={"claim_code": code.lower()})
    assert ok.status_code == 200 and ok.get_json()["patient_name"] is None  # a demo account never sees a real name
    assert client.post("/api/benefits/redeem", headers=_hdr(client, HOSPITAL), json={"claim_code": code}).get_json()["error_code"] == "ALREADY_USED"
    wallet = client.get("/api/benefits/wallet", headers=patient).get_json()
    assert wallet["counts"] == {"ready": 0, "used": 1, "expired": 0} and wallet["wallet"][0]["redeemed_at"]
    assert "redeemed_by_user_id" not in wallet["wallet"][0]
    assert any(n["title"] == "Offer used" for n in store.query("notifications", [("user_id", "==", uid)]))


def test_codes_from_before_stage_9_still_find_their_provider(client):
    uid, _ = _register(client)
    store.set_doc("benefit_claims", "clm-old", {"id": "clm-old", "benefit_id": "ben-1", "provider_name": "x", "patient_user_id": uid, "claim_code": "SC-BEN-0LD00001", "status": "approved"})
    store.set_doc("benefit_claims", "clm-lost", {"id": "clm-lost", "benefit_id": "gone", "provider_name": "x", "patient_user_id": uid, "claim_code": "SC-BEN-0LD00002", "status": "approved"})
    hospital = _hdr(client, HOSPITAL)
    assert client.post("/api/benefits/redeem", headers=hospital, json={"claim_code": "SC-BEN-0LD00002"}).status_code == 403
    assert client.post("/api/benefits/redeem", headers=hospital, json={"claim_code": "SC-BEN-0LD00001"}).status_code == 200
    assert store.get_doc("benefit_wallet", "clm-old") is None  # no half-empty wallet entry appears


def test_expired_offers_cannot_be_taken_or_used(client):
    _, patient = _register(client)
    store.set_doc("benefits", "ben-s9", {"id": "ben-s9", "provider_id": "lab-1", "provider_type": "laboratory", "provider_name": "Demo lab", "title": "T", "status": "approved", "valid_until": day(5)})
    code = client.post("/api/benefits/claim", headers=patient, json={"benefit_id": "ben-s9"}).get_json()["claim"]["claim_code"]
    store.set_doc("benefits", "ben-s9", {"valid_until": day(-1)}, merge=True)
    assert "ben-s9" not in [b["id"] for b in client.get("/api/benefits", headers=patient).get_json()["benefits"]]
    assert client.post("/api/benefits/claim", headers=_register(client)[1], json={"benefit_id": "ben-s9"}).status_code == 404
    for name in ("benefit_claims", "benefit_wallet"):
        row = next(c for c in store.query(name) if c["claim_code"] == code)
        store.set_doc(name, row["id"], {"valid_until": day(-1)}, merge=True)
    assert client.post("/api/benefits/redeem", headers=_hdr(client, LAB), json={"claim_code": code}).get_json()["error_code"] == "OFFER_EXPIRED"
    assert client.get("/api/benefits/wallet", headers=patient).get_json()["wallet"][0]["state"] == "expired"


def test_provider_offers_need_approval(client):
    lab, admin = _hdr(client, LAB), _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    body = {"title": "10% off a sugar test", "description": "For everybody", "terms": "Once per person", "valid_until": day(30)}
    for bad in ({"title": ""}, {"terms": ""}, {"valid_until": day(-1)}, {"valid_until": day(800)}):
        assert client.post("/api/benefits/offers", headers=lab, json={**body, **bad}).status_code == 422
    assert client.post("/api/benefits/offers", headers=_hdr(client, PATIENT), json=body).status_code == 403
    assert client.post("/api/benefits/offers", headers=_register(client, "pharmacy_admin", organization_name="New pharmacy")[1], json=body).status_code == 403  # not verified yet
    offer = client.post("/api/benefits/offers", headers=lab, json=body).get_json()["offer"]
    assert offer["status"] == "pending" and offer["offer_label"] == "DEMONSTRATION OFFER"
    patient = _register(client)[1]
    assert offer["id"] not in [b["id"] for b in client.get("/api/benefits", headers=patient).get_json()["benefits"]]
    assert any(n["title"] == "Offer waiting for approval" for n in client.get("/api/notifications", headers=admin).get_json()["notifications"])
    client.post(f"/api/admin/benefits/moderate/{offer['id']}", headers=admin, json={"status": "approved"})
    code = client.post("/api/benefits/claim", headers=patient, json={"benefit_id": offer["id"]}).get_json()["claim"]["claim_code"]
    client.post("/api/benefits/redeem", headers=lab, json={"claim_code": code})
    row = next(o for o in client.get("/api/benefits/offers", headers=lab).get_json()["offers"] if o["id"] == offer["id"])
    assert (row["claimed"], row["used"]) == (1, 1) and code not in json.dumps(row)  # only the end of the code
    assert client.post(f"/api/benefits/offers/{offer['id']}/withdraw", headers=_hdr(client, PHARMACY)).status_code == 404
    assert client.post(f"/api/benefits/offers/{offer['id']}/withdraw", headers=lab).get_json()["offer"]["status"] == "withdrawn"


# ---------------------------------------------------------------------------------------------
# ABHA practice version
# ---------------------------------------------------------------------------------------------


def test_abha_is_linked_only_by_the_practice_code_and_ends_completely(client):
    import io

    _, hdr = _register(client, abha_id="typed.only@sbx")
    start = client.get("/api/abha/status", headers=hdr).get_json()
    assert start["linked"] is False and start["abha_connection"] is None and start["unverified_abha_id"] == "typed.only@sbx"
    assert start["mode"] == DATA_SIMULATED and {p["status"] for p in start["parts"]} == {"DEMO", "NOT_CONFIGURED"}
    rec = client.post("/api/records/upload", headers=hdr, data={"file": (io.BytesIO(b"x"), "a.txt"), "title": "A"}, content_type="multipart/form-data").get_json()["record"]["id"]
    assert client.put("/api/abha/records", headers=hdr, json={"record_ids": [rec]}).status_code == 409
    for _ in range(2):  # linking twice leaves one active consent
        txn = client.post("/api/abha/link", headers=hdr, json={"action": "initiate", "abha_id": "real.test@sbx"}).get_json()
        assert client.post("/api/abha/link", headers=hdr, json={"action": "confirm", "txn_id": txn["txn_id"], "otp_code": txn["dev_otp_preview"]}).status_code == 200
    linked = client.get("/api/abha/status", headers=hdr).get_json()
    assert linked["linked"] and [c["status"] for c in linked["consents"]].count("active") == 1
    assert client.put("/api/abha/records", headers=hdr, json={"record_ids": [rec]}).get_json()["abha_connection"]["linked_record_ids"] == [rec]
    assert client.put("/api/abha/records", headers=hdr, json={"record_ids": ["rec-of-somebody-else"]}).status_code == 422
    client.post("/api/abha/revoke", headers=hdr)
    over = client.get("/api/abha/status", headers=hdr).get_json()
    assert not over["linked"] and all(c["status"] == "revoked" for c in over["consents"])


# ---------------------------------------------------------------------------------------------
# Medicines, reminders and notifications
# ---------------------------------------------------------------------------------------------


def test_medicine_input_is_checked_and_entries_can_be_removed(client):
    _, hdr = _register(client)
    url = "/api/medicines/reminders"
    good = {"medicine_name": "DEMO Vitamin C", "dosage": "1 tablet", "schedule_times": ["20:00", "08:00", "08:00"]}
    for bad in ({"schedule_times": ["8 o'clock"]}, {"schedule_times": "08:00"}, {"schedule_times": [f"0{i}:00" for i in range(9)]}, {"medicine_name": ""}, {"dosage": "x" * 121}, {"start_date": day(3), "end_date": day(1)}):
        assert client.post(url, headers=hdr, json={**good, **bad}).status_code == 422, bad
    med = client.post(url, headers=hdr, json=good).get_json()["reminder"]
    assert med["schedule_times"] == ["08:00", "20:00"] and med["is_running"]
    assert client.post(f"{url}/{med['id']}/log", headers=hdr, json={"status": "eaten"}).status_code == 422
    other = _register(client)[1]
    assert client.delete(f"{url}/{med['id']}", headers=other).status_code == 404
    assert client.delete(f"{url}/{med['id']}", headers=hdr).status_code == 200
    assert client.get(url, headers=hdr).get_json()["reminders"] == []


def test_reminders_appear_once_and_at_the_right_time(client):
    uid, hdr = _register(client)
    user = get_user(uid)
    today = datetime.now(INDIA_TZ).replace(hour=8, minute=0, second=0, microsecond=0)
    client.post("/api/medicines/reminders", headers=hdr, json={"medicine_name": "SECRETMED", "dosage": "1", "schedule_times": ["08:30", "21:00"], "start_date": today.date().isoformat()})
    client.post("/api/medicines/reminders", headers=hdr, json={"medicine_name": "OLDMED", "dosage": "1", "schedule_times": ["08:30"], "start_date": day(-9), "end_date": day(-2)})
    appt = _visit(client, hdr, visit_type="online", when=day(1), slot="11:30")
    store.add_doc("insurance_documents", {"patient_user_id": uid, "insurer_name": "Example Insurer", "policy_number": "PN-1", "expiry_date": (today.date() + timedelta(days=6)).isoformat()})

    def kinds(now):
        rows = reminder_service.due_reminders(user, now)
        assert "SECRETMED" not in str(rows) and "PN-1" not in str(rows)
        return sorted(r[1] for r in rows)

    visit_day = datetime.strptime(appt["appointment_date"], "%Y-%m-%d").replace(tzinfo=INDIA_TZ)
    assert kinds(today) == ["appointment", "insurance"]  # tomorrow's visit, policy in 6 days, no dose yet
    due = [r for r in reminder_service.due_reminders(user, today.replace(hour=9)) if r[1] == "medicine"]
    assert len(due) == 1 and due[0][3].startswith("One medicine is due at 08:30")
    assert "medicine" not in kinds(today.replace(hour=11))  # two hours later it is no longer announced
    client.post(f"/api/medicines/reminders/{store.query('medicine_schedules', [('patient_user_id', '==', uid)])[0]['id']}/log", headers=hdr, json={"status": "taken"})
    titles = [r[2] for r in reminder_service.due_reminders(user, visit_day.replace(hour=11, minute=16))]
    assert "Online visit starts soon" in titles and "Visit today" not in titles
    assert "Online visit starts soon" not in [r[2] for r in reminder_service.due_reminders(user, visit_day.replace(hour=11, minute=31))]

    # Loading the messages writes each reminder once, and a read one stays read.
    def announced():
        store.delete_ephemeral(f"reminders:{uid}")
        return [n for n in client.get("/api/notifications", headers=hdr).get_json()["notifications"] if n.get("is_reminder")]

    first = announced()
    assert len(first) >= 2
    client.patch(f"/api/notifications/{first[0]['id']}/read", headers=hdr)
    second = announced()
    assert len(second) == len(first) and next(n for n in second if n["id"] == first[0]["id"])["is_read"]


def test_a_ticked_dose_is_not_announced(client):
    uid, hdr = _register(client)
    now = datetime.now(INDIA_TZ)
    med = client.post("/api/medicines/reminders", headers=hdr, json={"medicine_name": "M", "dosage": "1", "schedule_times": ["08:30"], "start_date": now.date().isoformat()}).get_json()["reminder"]
    at_nine = now.replace(hour=9, minute=0)
    assert [r for r in reminder_service.due_reminders(get_user(uid), at_nine) if r[1] == "medicine"]
    client.post(f"/api/medicines/reminders/{med['id']}/log", headers=hdr, json={"status": "skipped"})
    assert not [r for r in reminder_service.due_reminders(get_user(uid), at_nine) if r[1] == "medicine"]


def test_mark_all_read_touches_only_own_messages(client):
    uid, hdr = _register(client)
    other, other_hdr = _register(client)
    for person in (uid, uid, other):
        store.add_doc("notifications", {"user_id": person, "category": "system", "title": "T", "body": "B", "is_read": False})
    assert client.post("/api/notifications/read-all", headers=hdr).get_json()["marked"] == 2
    assert client.get("/api/notifications", headers=hdr).get_json()["unread"] == 0
    assert client.get("/api/notifications", headers=other_hdr).get_json()["unread"] == 1


def test_a_broken_reminder_does_not_hide_messages(client, monkeypatch):
    uid, hdr = _register(client)
    store.add_doc("notifications", {"user_id": uid, "category": "system", "title": "Keep me", "body": "B", "is_read": False})
    monkeypatch.setattr("app.routes.ecosystem_routes.write_due_reminders", lambda user: 1 / 0)
    assert [n["title"] for n in client.get("/api/notifications", headers=hdr).get_json()["notifications"]] == ["Keep me"]


def test_admins_hear_about_new_accounts_to_verify(client):
    admin = _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    uid, _ = _register(client, "pharmacy_admin", organization_name="Waiting Pharmacy")
    notes = client.get("/api/notifications", headers=admin).get_json()["notifications"]
    assert [n for n in notes if n.get("resource_id") == uid and n["title"] == "New account to verify"]
    patient, _ = _register(client)
    assert not [n for n in client.get("/api/notifications", headers=admin).get_json()["notifications"] if n.get("resource_id") == patient]


# ---------------------------------------------------------------------------------------------
# A hospital that is already in the public list
# ---------------------------------------------------------------------------------------------


@pytest.fixture
def listed():
    hid = f"hfr-s9-{uuid.uuid4().hex[:8]}"
    with get_db_session() as db:
        db.add(Hospital(id=hid, name=f"Listed Hospital {hid}", facility_type="Hospital", state="Karnataka", district="Bengaluru", city="Bengaluru", pincode="560001", source_type="smartcare_public_directory", verification_status="unverified", is_verified=False, is_mock_data=False))
    return hid


def _hospital(hid):
    with get_db_session() as db:
        h = db.get(Hospital, hid)
        return {"name": h.name, "is_verified": h.is_verified, "status": h.verification_status, "legacy": h.legacy_hospital_id}


def test_a_listed_hospital_can_be_claimed_after_a_review(client, listed):
    uid, hdr = _register(client, "hospital_admin", hospital_name="My Hospital")
    admin = _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    again = client.post("/api/hfr/hospitals/register", headers=hdr, json={"name": _hospital(listed)["name"], "state": "Karnataka", "city": "Bengaluru", "pincode": "560001"})
    assert again.status_code == 409 and again.get_json()["can_claim"] is True and again.get_json()["existing_hospital_id"] == listed
    url, good = f"/api/hfr/hospitals/{listed}/claim", {"position": "Manager", "proof_url": "https://hospital.example.org/team"}
    assert client.post(url, headers=hdr, json={**good, "proof_url": "my word"}).status_code == 422
    assert client.post(url, headers=_hdr(client, HOSPITAL), json=good).get_json()["error_code"] == "DEMO_ACCOUNT"
    assert client.post(url, headers=_hdr(client, PATIENT), json=good).status_code == 403
    claim = client.post(url, headers=hdr, json=good)
    assert claim.status_code == 201, claim.get_json()
    cid = claim.get_json()["claim"]["id"]
    assert client.post(url, headers=hdr, json=good).get_json()["error_code"] == "CLAIM_PENDING"
    # Nothing is managed before the decision.
    assert client.get("/api/hfr/my-hospital", headers=hdr).get_json()["hospital"] is None
    assert client.put(f"/api/hfr/hospitals/{listed}", headers=hdr, json={"phone": "1"}).status_code == 403
    assert cid in [c["id"] for c in client.get("/api/admin/overview", headers=admin).get_json()["pending_hospital_claims"]]
    decide = f"/api/hfr/hospital-claims/{cid}/decision"
    assert client.post(decide, headers=hdr, json={"decision": "approve"}).status_code == 403
    assert client.post(decide, headers=admin, json={"decision": "approve"}).status_code == 200
    assert client.post(decide, headers=admin, json={"decision": "reject", "reason": "late"}).get_json()["error_code"] == "ALREADY_DECIDED"
    assert client.get("/api/hfr/my-hospital", headers=hdr).get_json()["hospital_id"] == listed
    after = _hospital(listed)
    assert after["is_verified"] is False and after["legacy"]  # managing an entry is not a verification
    assert listed in [f["id"] for f in client.get("/api/admin/overview", headers=admin).get_json()["pending_facilities"]]
    _, rival = _register(client, "hospital_admin", hospital_name="Other")
    assert client.post(url, headers=rival, json=good).get_json()["error_code"] == "ALREADY_MANAGED"


def test_a_refused_claim_gives_the_reason_and_no_access(client, listed):
    _, hdr = _register(client, "hospital_admin", hospital_name="My Hospital")
    admin = _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    cid = client.post(f"/api/hfr/hospitals/{listed}/claim", headers=hdr, json={"position": "Manager", "proof_url": "https://hospital.example.org/"}).get_json()["claim"]["id"]
    assert client.post(f"/api/hfr/hospital-claims/{cid}/decision", headers=admin, json={"decision": "reject"}).status_code == 422
    client.post(f"/api/hfr/hospital-claims/{cid}/decision", headers=admin, json={"decision": "reject", "reason": "No proof"})
    mine = client.get("/api/hfr/hospital-claims/mine", headers=hdr).get_json()["claims"][0]
    assert mine["status"] == "rejected" and mine["decision_reason"] == "No proof"
    assert client.get("/api/hfr/my-hospital", headers=hdr).get_json()["hospital"] is None


def test_renaming_a_verified_hospital_asks_for_a_new_review(client):
    _, hdr = _register(client, "hospital_admin", hospital_name="Rename Hospital")
    name = f"Rename Hospital {uuid.uuid4().hex[:6]}"
    hid = client.post("/api/hfr/hospitals/register", headers=hdr, json={"name": name, "state": "Karnataka", "city": "Mysuru", "pincode": "570001"}).get_json()["hospital_id"]
    admin = _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    client.post(f"/api/hfr/hospitals/{hid}/verify", headers=admin, json={"decision": "verified", "evidence_reference": "https://register.example.org/1"})
    assert _hospital(hid)["is_verified"]
    same = client.put(f"/api/hfr/hospitals/{hid}", headers=hdr, json={"name": name, "phone": "0000012345"})
    assert same.get_json()["review_again"] is False and _hospital(hid)["is_verified"]
    renamed = client.put(f"/api/hfr/hospitals/{hid}", headers=hdr, json={"name": "Famous Institute"})
    assert renamed.get_json()["review_again"] is True
    assert _hospital(hid)["is_verified"] is False and _hospital(hid)["status"] == "pending_review"


def test_stored_demo_data_gets_its_providers(client):
    """Databases from before Stage 9 have offers without a provider; the start corrects only the demo ones."""
    from app.db.demo_identity import apply_demo_identity_corrections

    store.set_doc("benefits", "ben-1", {"provider_id": None, "valid_until": day(-5)}, merge=True)
    apply_demo_identity_corrections(sql=False, documents=True)
    ben = store.get_doc("benefits", "ben-1")
    assert ben["provider_id"] == "hosp-1" and ben["valid_until"] > date.today().isoformat()
    before = store.get_doc("benefits", "ben-1")["updated_at"]
    apply_demo_identity_corrections(sql=False, documents=True)
    assert store.get_doc("benefits", "ben-1")["updated_at"] == before
