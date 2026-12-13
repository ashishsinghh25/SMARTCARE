"""Online consultations: one room per appointment, a waiting room, and who may enter when.

- The room belongs to an online appointment. Only its patient and its doctor can enter.
- It opens 15 minutes before the visit and closes 4 hours after it. Visits between two demo accounts
  can be tried at any time.
- The patient waits until the doctor starts the call. Nothing is recorded, and text messages are
  passed on without being stored.
- Who is in a room is kept in memory, so the app runs as one worker (see docs).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import secrets
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from app.config.settings import settings
from app.services import integration_health
from app.services.access_control import for_viewer, is_consultation_participant
from app.services.data_classification import is_simulated_document
from app.services.firebase_service import firebase_gw, utc_now_iso
from app.services.partner_service import INDIA_TZ, hides_patient, india_now, notify, parse_iso
from app.services.user_service import get_user

logger = logging.getLogger("smartcare.consultations")

ROOM_PREFIX = "webrtc-"
ENTER_BEFORE = timedelta(minutes=15)
ENTER_AFTER = timedelta(hours=4)
TURN_CREDENTIAL_SECONDS = 5 * 3600
ACTIVE_APPOINTMENTS = {"confirmed", "rescheduled"}
WAITING, RUNNING, ENDED = "waiting", "in_progress", "completed"
OPEN_STATUSES = {WAITING, RUNNING, "ready"}  # "ready": rooms created before Stage 9

NOT_CONFIGURED_NOTE = (
    "No relay server (TURN) is set up, so picture and sound connect only on some networks. "
    "If the call does not connect, write messages here or agree on a phone call."
)


class NotAllowed(Exception):
    """The room cannot be used now. The message is safe to show."""

    def __init__(self, message: str, code: str, status: int = 409, **extra: Any) -> None:
        super().__init__(message)
        self.message, self.code, self.status, self.extra = message, code, status, extra


# ---------------------------------------------------------------------------------------------
# Who is in which room
# ---------------------------------------------------------------------------------------------


class _Presence:
    """room -> role -> (socket id, number of this connection). One connection per person."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._rooms: dict[str, dict[str, tuple[str, int]]] = {}
        self._connected: dict[str, set[str]] = {}
        self._count = 0

    def enter(self, room: str, role: str, sid: str) -> Optional[str]:
        """Returns the socket this person used before, if it was another one."""
        with self._lock:
            self._count += 1
            people = self._rooms.setdefault(room, {})
            old = people.get(role)
            people[role] = (sid, self._count)
            self._connected.pop(room, None)
            return old[0] if old and old[0] != sid else None

    def leave(self, sid: str, room: Optional[str] = None) -> list[str]:
        """Forget this socket; returns the rooms it was in."""
        with self._lock:
            left = []
            for name in [room] if room else list(self._rooms):
                people = self._rooms.get(name, {})
                for role in [r for r, (s, _n) in people.items() if s == sid]:
                    del people[role]
                    left.append(name)
                if not people:
                    self._rooms.pop(name, None)
                    self._connected.pop(name, None)
            return left

    def role_of(self, room: str, sid: str) -> Optional[str]:
        with self._lock:
            return next((role for role, (s, _n) in self._rooms.get(room, {}).items() if s == sid), None)

    def people(self, room: str) -> dict[str, int]:
        """role -> connection number; 0 means not in the room. A new number means a new connection."""
        with self._lock:
            people = self._rooms.get(room, {})
            return {role: people[role][1] if role in people else 0 for role in ("patient", "doctor")}

    def report_connected(self, room: str, role: str) -> bool:
        """True when the second person reports that picture and sound arrive."""
        with self._lock:
            seen = self._connected.setdefault(room, set())
            new = role not in seen
            seen.add(role)
            return new and len(seen) == 2

    def clear(self, room: str) -> None:
        with self._lock:
            self._rooms.pop(room, None)
            self._connected.pop(room, None)


presence = _Presence()


# ---------------------------------------------------------------------------------------------
# Rules
# ---------------------------------------------------------------------------------------------


def visit_window(appt: dict[str, Any]) -> Optional[tuple[datetime, datetime]]:
    try:
        start = datetime.strptime(f"{appt.get('appointment_date')} {appt.get('slot_time')}", "%Y-%m-%d %H:%M").replace(tzinfo=INDIA_TZ)
    except ValueError:
        return None
    return start - ENTER_BEFORE, start + ENTER_AFTER


def is_demo_visit(appt: dict[str, Any]) -> bool:
    return all(is_simulated_document(get_user(appt.get(f))) for f in ("patient_user_id", "doctor_user_id"))


def check_visit(appt: dict[str, Any]) -> None:
    """Raises NotAllowed unless the room of this appointment may be used right now."""
    if appt.get("visit_type") != "online":
        raise NotAllowed("This visit takes place at the hospital. There is no online room for it.", "NOT_AN_ONLINE_VISIT")
    if appt.get("status") not in ACTIVE_APPOINTMENTS:
        raise NotAllowed(f"This appointment is {str(appt.get('status')).replace('_', ' ')}. Its online room is closed.", "APPOINTMENT_NOT_ACTIVE")
    if hides_patient(get_user(appt.get("doctor_user_id")), get_user(appt.get("patient_user_id"))):
        # Anyone can sign in as the demo doctor, so a real person's camera must never reach that account.
        raise NotAllowed(
            "This is a demo doctor whose password is public, so your camera and microphone are never connected to it. Use the demo patient account to try online visits.",
            "DEMO_ORGANISATION_PRIVACY",
            403,
        )
    window = visit_window(appt)
    if window is None:
        raise NotAllowed("This appointment has no valid date and time.", "INVALID_VISIT_TIME")
    if is_demo_visit(appt):
        return
    opens, closes = window
    now = india_now()
    if now < opens:
        raise NotAllowed("The waiting room opens 15 minutes before your visit.", "TOO_EARLY", opens_at=opens.isoformat())
    if now > closes:
        raise NotAllowed("The time for this visit is over. Please book a new one.", "VISIT_OVER")


def room_of(cons: dict[str, Any]) -> str:
    return cons.get("room_id") or f"{ROOM_PREFIX}{cons['id']}"


def get_for(user: dict[str, Any], cons_id: str) -> dict[str, Any]:
    cons = firebase_gw.store.get_doc("consultations", cons_id)
    if not cons:
        raise NotAllowed("Consultation not found", "NOT_FOUND", 404)
    if not is_consultation_participant(user, cons):
        raise NotAllowed("You are not a participant of this consultation", "FORBIDDEN_OWNERSHIP", 403)
    return cons


def enter(user: dict[str, Any], cons_id: str) -> dict[str, Any]:
    """The room, if this person may be in it at this moment."""
    cons = get_for(user, cons_id)
    if cons.get("status") not in OPEN_STATUSES:
        raise NotAllowed("This consultation has ended.", "CONSULTATION_ENDED")
    role = role_in(cons, user)
    if role == "doctor" and user.get("verification_status") != "verified":
        raise NotAllowed("Your account must be verified before you can see patients.", "VERIFICATION_REQUIRED", 403)
    appt = firebase_gw.store.get_doc("appointments", cons.get("appointment_id") or "")
    if not appt:
        raise NotAllowed("The appointment of this consultation no longer exists", "APPOINTMENT_NOT_ACTIVE")
    check_visit(appt)
    return cons


def role_in(cons: dict[str, Any], user: dict[str, Any]) -> str:
    return "doctor" if user["id"] == cons.get("doctor_user_id") else "patient"


def open_room(appt: dict[str, Any], user: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """The one open room of this appointment. Returns (room, newly created).

    After the doctor or patient ended a consultation only the doctor can open a new room.
    """
    check_visit(appt)

    def txn(store):
        rows = store.query("consultations", [("appointment_id", "==", appt["id"])])
        still_open = next((c for c in rows if c.get("status") in OPEN_STATUSES), None)
        if still_open:
            return still_open, False
        if rows and user["id"] != appt.get("doctor_user_id"):
            raise NotAllowed("This consultation has ended. Your doctor can open it again if you still need to talk.", "CONSULTATION_ENDED")
        cons_id = f"cons-{uuid.uuid4().hex[:10]}"
        return (
            store.set_doc(
                "consultations",
                cons_id,
                {
                    "id": cons_id,
                    "appointment_id": appt["id"],
                    "patient_user_id": appt["patient_user_id"],
                    "doctor_id": appt["doctor_id"],
                    "doctor_user_id": appt.get("doctor_user_id"),
                    "room_id": f"{ROOM_PREFIX}{cons_id}",
                    "recording_enabled": False,  # consultations are never recorded
                    "status": WAITING,
                },
            ),
            True,
        )

    return firebase_gw.store.run_atomic(txn)


# ---------------------------------------------------------------------------------------------
# Events to the people in a room
# ---------------------------------------------------------------------------------------------

_socketio: Any = None


def use_socketio(socketio: Any) -> None:
    global _socketio
    _socketio = socketio


def room_state(cons: dict[str, Any]) -> dict[str, Any]:
    room = room_of(cons)
    return {"room_id": room, "status": cons.get("status"), "people": presence.people(room), "started_at": cons.get("started_at")}


def tell_room(cons: dict[str, Any]) -> None:
    if _socketio is not None:
        _socketio.emit("consultation_state", room_state(cons), to=room_of(cons))


def mark_entered(cons: dict[str, Any], role: str) -> dict[str, Any]:
    """Tell the other person once that somebody is waiting for them."""
    if cons.get(f"{role}_first_entered_at"):
        return cons
    cons = firebase_gw.store.set_doc("consultations", cons["id"], {f"{role}_first_entered_at": utc_now_iso()}, merge=True)
    other = "doctor" if role == "patient" else "patient"
    if not presence.people(room_of(cons))[other]:
        text = "Your patient is in the online waiting room." if role == "patient" else "Your doctor is in the online room and waits for you."
        notify(cons.get(f"{other}_user_id"), "consultation", "Online visit", text, resource_id=cons["appointment_id"])
    return cons


def start(cons: dict[str, Any]) -> dict[str, Any]:
    if not presence.people(room_of(cons))["patient"]:
        raise NotAllowed("The patient is not in the waiting room yet.", "PATIENT_NOT_PRESENT")
    if cons.get("status") != RUNNING:
        cons = firebase_gw.store.set_doc("consultations", cons["id"], {"status": RUNNING, "started_at": cons.get("started_at") or utc_now_iso()}, merge=True)
    tell_room(cons)
    return cons


def end(cons: dict[str, Any], by: str) -> dict[str, Any]:
    """Close the room for good: both browsers are told to hang up and later signals are refused."""
    if cons.get("status") in OPEN_STATUSES:
        cons = firebase_gw.store.set_doc(
            "consultations", cons["id"], {"status": ENDED, "ended_at": utc_now_iso(), "ended_by": by, "callback_phone": None}, merge=True
        )
    room = room_of(cons)
    presence.clear(room)
    if _socketio is not None:
        _socketio.emit("consultation_ended", {"room_id": room, "by": by}, to=room)
        _socketio.close_room(room)
    return cons


def end_for_appointment(appointment_id: str, by: str) -> None:
    """A cancelled, refused or completed appointment has no open room."""
    for cons in firebase_gw.store.query("consultations", [("appointment_id", "==", appointment_id)]):
        if cons.get("status") in OPEN_STATUSES:
            end(cons, by)


def report_connected(cons: dict[str, Any], role: str) -> None:
    """Both browsers say that the call works: only now is video counted as LIVE on the status page."""
    if presence.report_connected(room_of(cons), role):
        integration_health.record("video", True, "a call connected")
        if not cons.get("connected_at"):
            firebase_gw.store.set_doc("consultations", cons["id"], {"connected_at": utc_now_iso()}, merge=True)


# ---------------------------------------------------------------------------------------------
# Connection servers
# ---------------------------------------------------------------------------------------------


def relay_configured() -> bool:
    return bool(settings.WEBRTC_TURN_URL and (settings.WEBRTC_TURN_SECRET or (settings.WEBRTC_TURN_USERNAME and settings.WEBRTC_TURN_PASSWORD)))


def ice_servers() -> list[dict[str, Any]]:
    """Addresses the browsers use to find each other. Relay passwords are given out per call where possible."""
    servers: list[dict[str, Any]] = []
    if settings.WEBRTC_STUN_URL:
        servers.append({"urls": [u.strip() for u in settings.WEBRTC_STUN_URL.split(",") if u.strip()]})
    if relay_configured():
        urls = [u.strip() for u in settings.WEBRTC_TURN_URL.split(",") if u.strip()]
        if settings.WEBRTC_TURN_SECRET:
            # coturn "use-auth-secret": a password that stops working after some hours.
            username = f"{int(time.time()) + TURN_CREDENTIAL_SECONDS}:{secrets.token_hex(6)}"
            digest = hmac.new(settings.WEBRTC_TURN_SECRET.encode(), username.encode(), hashlib.sha1).digest()
            credential = base64.b64encode(digest).decode()
        else:
            username, credential = settings.WEBRTC_TURN_USERNAME, settings.WEBRTC_TURN_PASSWORD
        servers.append({"urls": urls, "username": username, "credential": credential})
    return servers


def video_setup() -> dict[str, Any]:
    if relay_configured():
        return {"status": "READY", "note": ""}
    return {"status": "NOT_CONFIGURED", "note": NOT_CONFIGURED_NOTE}


# ---------------------------------------------------------------------------------------------
# What a person sees
# ---------------------------------------------------------------------------------------------


def session_view(cons: dict[str, Any], user: dict[str, Any]) -> dict[str, Any]:
    started, ended = parse_iso(cons.get("started_at")), parse_iso(cons.get("ended_at"))
    view = {
        "id": cons["id"],
        "appointment_id": cons.get("appointment_id"),
        "room_id": room_of(cons),
        "role": role_in(cons, user),
        "status": WAITING if cons.get("status") == "ready" else cons.get("status"),
        "created_at": cons.get("created_at"),
        "started_at": cons.get("started_at"),
        "connected_at": cons.get("connected_at"),
        "ended_at": cons.get("ended_at"),
        "ended_by": cons.get("ended_by"),
        "minutes": max(1, round((ended - started).total_seconds() / 60)) if started and ended else None,
        "recording_enabled": False,
        "people": presence.people(room_of(cons)),
    }
    if cons.get("status") in OPEN_STATUSES:
        # Only a number the patient typed for this visit, and only while the room is open.
        view["callback_phone"] = cons.get("callback_phone")
    return view


def _clinic_phone(appt: dict[str, Any]) -> Optional[str]:
    """The hospital's public number (never the doctor's private one)."""
    hospital = firebase_gw.store.get_doc("hospitals", appt.get("hospital_id") or "")
    return (hospital or {}).get("phone") or None


def visit_view(appt: dict[str, Any], user: dict[str, Any]) -> dict[str, Any]:
    window = visit_window(appt)
    shown = for_viewer(user, appt)
    view = {
        "appointment_id": appt["id"],
        "doctor_id": appt.get("doctor_id"),
        "doctor_name": appt.get("doctor_name"),
        "patient_name": shown.get("patient_name"),
        "department": appt.get("department"),
        "hospital_name": appt.get("hospital_name"),
        "clinic_phone": _clinic_phone(appt),
        "appointment_date": appt.get("appointment_date"),
        "slot_time": appt.get("slot_time"),
        "opens_at": window[0].isoformat() if window else None,
        "closes_at": window[1].isoformat() if window else None,
        "is_demo": is_demo_visit(appt),
        "can_enter": True,
        "reason": None,
        "reason_code": None,
    }
    try:
        check_visit(appt)
    except NotAllowed as err:
        view.update(can_enter=False, reason=err.message, reason_code=err.code)
    return view


def visits_for(user: dict[str, Any]) -> dict[str, Any]:
    """Coming online visits (with their room) and the history of earlier ones."""
    store = firebase_gw.store
    mine: dict[str, dict[str, Any]] = {}
    sessions: dict[str, dict[str, Any]] = {}
    for field in ("patient_user_id", "doctor_user_id"):
        mine.update({a["id"]: a for a in store.query("appointments", [(field, "==", user["id"])])})
        sessions.update({c["id"]: c for c in store.query("consultations", [(field, "==", user["id"])])})
    open_by_visit = {c["appointment_id"]: c for c in sessions.values() if c.get("status") in OPEN_STATUSES}
    visits = []
    for appt in mine.values():
        if appt.get("visit_type") != "online" or appt.get("status") not in ACTIVE_APPOINTMENTS:
            continue
        view = visit_view(appt, user)
        if view["reason_code"] == "VISIT_OVER":
            continue
        room = open_by_visit.get(appt["id"])
        visits.append({**view, "session": session_view(room, user) if room else None})
    visits.sort(key=lambda v: f"{v['appointment_date']}{v['slot_time']}")
    history = []
    for cons in sessions.values():
        if cons.get("status") in OPEN_STATUSES:
            continue
        appt = mine.get(cons.get("appointment_id")) or {}
        shown = for_viewer(user, appt) if appt else {}
        history.append(
            {
                **session_view(cons, user),
                "doctor_name": appt.get("doctor_name"),
                "patient_name": shown.get("patient_name"),
                "appointment_date": appt.get("appointment_date"),
                "slot_time": appt.get("slot_time"),
            }
        )
    history.sort(key=lambda c: c.get("ended_at") or "", reverse=True)
    return {"visits": visits, "history": history[:100], "video": video_setup(), "server_time": datetime.now(timezone.utc).isoformat()}
