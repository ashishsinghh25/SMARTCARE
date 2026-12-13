import re
import uuid

from flask import Blueprint, g, jsonify, request
from flask_socketio import emit, join_room, leave_room

from app.middleware.auth_middleware import ROLE_DOCTOR, ROLE_PATIENT, authenticate_token, is_super_admin, log_audit, require_auth
from app.services import consultation_service as consultations
from app.services.access_control import has_care_relationship
from app.services.consultation_service import NotAllowed
from app.services.demo_fleet_live import broadcaster as demo_fleet_broadcaster
from app.services.firebase_service import firebase_gw, utc_now_iso
from app.services.partner_service import InvalidInput, bool_value, date_value, invalid_input_response, notify, text_value

tele_bp = Blueprint("telemedicine", __name__, url_prefix="/api")

MAX_SIGNAL_CHARS = 64_000  # a connection offer is a few thousand characters
MAX_MESSAGE_CHARS = 1000
MAX_MEDICINES = 30


@tele_bp.errorhandler(InvalidInput)
def _handle_invalid_input(err: InvalidInput):
    return invalid_input_response(err)


@tele_bp.errorhandler(NotAllowed)
def _handle_not_allowed(err: NotAllowed):
    return jsonify({"error": err.message, "error_code": err.code, **err.extra}), err.status


def _audit(action: str, cons: dict) -> None:
    log_audit(
        actor_user_id=g.current_user["id"],
        actor_role=g.current_user["role"],
        action=action,
        resource_type="consultations",
        resource_id=cons["id"],
        metadata={"patient_user_id": cons["patient_user_id"]},
    )


# --- Online consultations (rules: consultation_service.py) ---------------------------------------


@tele_bp.get("/consultations")
@require_auth(roles={ROLE_PATIENT, ROLE_DOCTOR})
def list_consultations():
    """My coming online visits, whether their room is open, and earlier consultations."""
    return jsonify(consultations.visits_for(g.current_user)), 200


@tele_bp.post("/consultations/create")
@require_auth(roles={ROLE_PATIENT, ROLE_DOCTOR}, require_verified=True)
def create_consultation():
    """Open the room of an online appointment. Both people get the same room."""
    data = request.get_json(silent=True) or {}
    appt = firebase_gw.store.get_doc("appointments", str(data.get("appointment_id") or ""))
    if not appt:
        return jsonify({"error": "Appointment not found"}), 404
    if g.current_user["id"] not in {appt.get("patient_user_id"), appt.get("doctor_user_id")}:
        return jsonify({"error": "Only the appointment's patient or doctor can start this consultation", "error_code": "FORBIDDEN_OWNERSHIP"}), 403
    cons, created = consultations.open_room(appt, g.current_user)
    if created:
        _audit("CONSULTATION_OPENED", cons)
    return jsonify({"consultation": consultations.session_view(cons, g.current_user)}), 201 if created else 200


@tele_bp.get("/consultations/<cons_id>/join")
@require_auth(roles={ROLE_PATIENT, ROLE_DOCTOR}, require_verified=True)
def join_consultation(cons_id: str):
    cons = consultations.enter(g.current_user, cons_id)
    appt = firebase_gw.store.get_doc("appointments", cons["appointment_id"])
    return jsonify(
        {
            "consultation": consultations.session_view(cons, g.current_user),
            "visit": consultations.visit_view(appt, g.current_user),
            "ice_servers": consultations.ice_servers(),
            "video": consultations.video_setup(),
            "privacy_notice": "Only you and the other person are in this room. Picture, sound and messages are not recorded or stored.",
        }
    ), 200


@tele_bp.post("/consultations/<cons_id>/start")
@require_auth(roles={ROLE_DOCTOR}, require_verified=True)
def start_consultation(cons_id: str):
    """The doctor lets the waiting patient in. Before this no picture or sound is exchanged."""
    cons = consultations.enter(g.current_user, cons_id)
    if consultations.role_in(cons, g.current_user) != "doctor":
        return jsonify({"error": "Only the doctor of this visit can start the call", "error_code": "FORBIDDEN_OWNERSHIP"}), 403
    first = not cons.get("started_at")
    cons = consultations.start(cons)
    if first:
        _audit("CONSULTATION_STARTED", cons)
    return jsonify({"consultation": consultations.session_view(cons, g.current_user)}), 200


@tele_bp.put("/consultations/<cons_id>/callback")
@require_auth(roles={ROLE_PATIENT})
def set_callback_phone(cons_id: str):
    """The patient may give a number for a phone call in case the video does not work."""
    cons = consultations.enter(g.current_user, cons_id)
    if consultations.role_in(cons, g.current_user) != "patient":
        return jsonify({"error": "Only the patient can give a number", "error_code": "FORBIDDEN_OWNERSHIP"}), 403
    data = request.get_json(silent=True) or {}
    allowed = bool_value(data, "allowed", label="Permission")
    phone = text_value(data, "phone", 20, required=allowed, label="Phone number")
    if allowed and not re.fullmatch(r"\+?[0-9 ()-]{6,20}", phone):
        raise InvalidInput("Phone number may contain digits, spaces, + and - only")
    cons = firebase_gw.store.set_doc("consultations", cons_id, {"callback_phone": phone if allowed else None}, merge=True)
    consultations.tell_room(cons)
    return jsonify({"consultation": consultations.session_view(cons, g.current_user)}), 200


@tele_bp.post("/consultations/<cons_id>/end")
@require_auth(roles={ROLE_DOCTOR, ROLE_PATIENT})
def end_consultation(cons_id: str):
    cons = consultations.get_for(g.current_user, cons_id)
    was_open = cons.get("status") in consultations.OPEN_STATUSES
    cons = consultations.end(cons, consultations.role_in(cons, g.current_user))
    if was_open:
        _audit("CONSULTATION_ENDED", cons)
    return jsonify({"consultation": consultations.session_view(cons, g.current_user)}), 200


# --- Prescriptions ------------------------------------------------------------------------------


def _medicines(raw) -> list:
    if not isinstance(raw, list) or not raw:
        raise InvalidInput("Write at least one medicine")
    if len(raw) > MAX_MEDICINES:
        raise InvalidInput(f"A prescription can hold at most {MAX_MEDICINES} medicines")
    out = []
    for item in raw:
        if not isinstance(item, dict) or len(item) > 10:
            raise InvalidInput("Each medicine must have a name")
        row = {key: text_value(item, key, 300, label=str(key)[:40]) for key in item}
        row["name"] = text_value(item, "name", 300, required=True, label="Medicine name")
        out.append(row)
    return out


@tele_bp.post("/prescriptions/create")
@require_auth(roles={ROLE_DOCTOR}, require_verified=True)
def create_prescription():
    data = request.get_json(silent=True) or {}
    patient_user_id = text_value(data, "patient_user_id", 80, required=True)
    medications = _medicines(data.get("medications"))
    diagnosis = text_value(data, "diagnosis_summary", 1000, label="Diagnosis")
    advice = text_value(data, "advice", 2000, label="Advice")
    follow_up = date_value(data["follow_up_date"], "Follow-up date").isoformat() if data.get("follow_up_date") else None
    doctor_user_id = g.current_user["id"]

    consultation_id = data.get("consultation_id")
    if consultation_id:
        cons = firebase_gw.store.get_doc("consultations", consultation_id)
        if not cons or cons.get("doctor_user_id") != doctor_user_id or cons.get("patient_user_id") != patient_user_id:
            return jsonify({"error": "This consultation is not between you and this patient", "error_code": "FORBIDDEN_OWNERSHIP"}), 403
    elif not has_care_relationship(doctor_user_id, patient_user_id):
        return jsonify(
            {
                "error": "You can only prescribe for patients who have an appointment or consultation with you.",
                "error_code": "NO_CARE_RELATIONSHIP",
            }
        ), 403

    rx = firebase_gw.store.add_doc(
        "prescriptions",
        {
            "consultation_id": consultation_id,
            "doctor_user_id": doctor_user_id,
            "doctor_name": g.current_user["full_name"],
            "patient_user_id": patient_user_id,
            "diagnosis_summary": diagnosis,
            "medications": medications,
            "advice": advice,
            "follow_up_date": follow_up,
        },
        doc_id=f"rx-{uuid.uuid4().hex[:10]}",
    )
    log_audit(actor_user_id=doctor_user_id, actor_role=ROLE_DOCTOR, action="PRESCRIPTION_CREATED", resource_type="prescriptions", resource_id=rx["id"])
    notify(patient_user_id, "prescription", "New prescription", f"{g.current_user['full_name']} wrote you a prescription.", resource_id=rx["id"])
    return jsonify({"prescription": rx}), 201


@tele_bp.get("/prescriptions")
@require_auth()
def list_prescriptions():
    user = g.current_user
    store = firebase_gw.store
    if is_super_admin(user):
        rxs = store.query("prescriptions")
    else:
        # Patients see their own; doctors see the ones they wrote. A pharmacy opens a prescription only
        # through an order the patient attached it to (pharmacy_routes), never through a list.
        found = {rx["id"]: rx for rx in store.query("prescriptions", [("patient_user_id", "==", user["id"])])}
        found.update({rx["id"]: rx for rx in store.query("prescriptions", [("doctor_user_id", "==", user["id"])])})
        rxs = list(found.values())
    return jsonify({"prescriptions": rxs}), 200


# --- The live connection of a consultation room ----------------------------------------------------


def register_telemedicine_sockets(socketio):
    consultations.use_socketio(socketio)

    def refuse(message: str, code: str = "NOT_ALLOWED") -> None:
        emit("webrtc_error", {"error": message, "error_code": code})

    def current_room(data):
        """(room id, my role), or None after telling the sender to join first."""
        room = str((data if isinstance(data, dict) else {}).get("room_id") or "")
        role = consultations.presence.role_of(room, request.sid)
        if role is None:
            refuse("Join the consultation room first", "JOIN_FIRST")
            return None
        return room, role

    def stored(room: str):
        return firebase_gw.store.get_doc("consultations", room[len(consultations.ROOM_PREFIX):])

    @socketio.on("webrtc_join")
    def on_join(data):
        data = data if isinstance(data, dict) else {}
        user, _claims, error = authenticate_token(str(data.get("token") or ""))
        room = str(data.get("room_id") or "")
        if error or not room.startswith(consultations.ROOM_PREFIX):
            refuse("Valid authentication and consultation room are required", "SIGN_IN_REQUIRED")
            return
        try:
            cons = consultations.enter(user, room[len(consultations.ROOM_PREFIX):])
        except NotAllowed as err:
            refuse(err.message, err.code)
            return
        role = consultations.role_in(cons, user)
        older = consultations.presence.enter(room, role, request.sid)
        if older:
            # The same person opened the room in another window: the newest one counts.
            socketio.emit("consultation_replaced", {"room_id": room}, to=older)
            socketio.server.leave_room(older, room, namespace="/")
        join_room(room)
        cons = consultations.mark_entered(cons, role)
        emit("consultation_joined", {"room_id": room, "role": role})
        consultations.tell_room(cons)

    @socketio.on("webrtc_signal")
    def on_signal(data):
        """Pass a connection message to the other person, only while the doctor has the call running."""
        found = current_room(data)
        if found is None:
            return
        room, role = found
        if (stored(room) or {}).get("status") != consultations.RUNNING:
            refuse("The doctor has not started the call yet", "NOT_STARTED")
            return
        if data.get("type") not in {"offer", "answer", "candidate"}:
            refuse("Unknown signal")
            return
        payload = {"room_id": room, "type": data["type"], "from": role, "call_id": str(data.get("call_id") or "")[:40]}
        if data["type"] == "candidate":
            candidate = data.get("candidate")
            if candidate is not None and not isinstance(candidate, dict):
                refuse("Unknown signal")
                return
            payload["candidate"] = candidate
        else:
            payload["sdp"] = str(data.get("sdp") or "")
        if len(str(payload)) > MAX_SIGNAL_CHARS:
            refuse("This signal is too large")
            return
        emit("webrtc_signal", payload, to=room, include_self=False)

    @socketio.on("webrtc_connected")
    def on_connected(data):
        found = current_room(data)
        if found:
            cons = stored(found[0])
            if cons and cons.get("status") == consultations.RUNNING:
                consultations.report_connected(cons, found[1])

    @socketio.on("consultation_message")
    def on_message(data):
        """Text for the other person. It is passed on and never stored."""
        found = current_room(data)
        if found is None:
            return
        text = str(data.get("text") or "").strip()
        if not text or len(text) > MAX_MESSAGE_CHARS:
            refuse(f"A message can have 1 to {MAX_MESSAGE_CHARS} characters", "MESSAGE_LENGTH")
            return
        emit("consultation_message", {"room_id": found[0], "from": found[1], "text": text, "at": utc_now_iso()}, to=found[0])

    def left(room: str) -> None:
        cons = stored(room)
        if cons:
            consultations.tell_room(cons)

    @socketio.on("webrtc_leave")
    def on_leave(data):
        for room in consultations.presence.leave(request.sid, str((data if isinstance(data, dict) else {}).get("room_id") or "")):
            leave_room(room)
            left(room)

    @socketio.on("disconnect")
    def on_disconnect(*_reason):
        # Socket.IO knows one "disconnect" handler for the whole application.
        demo_fleet_broadcaster.leave(request.sid)
        for room in consultations.presence.leave(request.sid):
            left(room)
