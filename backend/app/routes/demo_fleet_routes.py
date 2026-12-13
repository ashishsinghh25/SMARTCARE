"""The SIMULATED ambulance fleet around Sapthagiri NPS University (see services/demo_fleet_service.py).

These addresses never touch real units or real bookings: those are /api/ambulance/... .
"""
import math
from functools import wraps

from flask import Blueprint, g, jsonify, request
from flask_socketio import emit

from app.middleware.auth_middleware import ROLE_PATIENT, ROLE_STAFF, authenticate_token, is_super_admin, log_audit, require_auth
from app.models.schemas import STAFF_DEMO_FLEET
from app.services import demo_fleet_service as fleet
from app.services.demo_fleet_live import broadcaster
from app.utils.rate_limit import rate_limit

demo_fleet_bp = Blueprint("demo_fleet", __name__, url_prefix="/api/demo-fleet")

ACTIONS = {"start", "pause", "resume", "reset", "enable", "disable"}


def is_fleet_operator(user) -> bool:
    """The administrator, or the demo account that controls only this simulation and nothing else."""
    return is_super_admin(user) or bool(user and user.get("role") == ROLE_STAFF and user.get("staff_subrole") == STAFF_DEMO_FLEET)


def operator_only(view):
    @require_auth()
    @wraps(view)
    def checked(*args, **kwargs):
        if not is_fleet_operator(g.current_user):
            return jsonify({"error": "Only the operator of the demo fleet can do this", "error_code": "FORBIDDEN_ROLE"}), 403
        return view(*args, **kwargs)

    return checked


@demo_fleet_bp.errorhandler(fleet.FleetError)
def handle_fleet_error(err: fleet.FleetError):
    return jsonify({"error": err.message, "error_code": err.code}), err.status


def _invalid(message: str):
    return jsonify({"error": message, "error_code": "VALIDATION_ERROR"}), 422


def _number(value, low: float, high: float):
    """The value as a number inside the limits, or None."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        number = float(value)
    except ValueError:
        return None
    return number if math.isfinite(number) and low <= number <= high else None


def _body() -> dict:
    return request.get_json(silent=True) or {}


def _pickup(data: dict):
    lat, lng = _number(data.get("lat"), -90, 90), _number(data.get("lng"), -180, 180)
    return None if lat is None or lng is None else (round(lat, 6), round(lng, 6))


def _viewer_id() -> str:
    return g.current_user["id"]


def _my_view() -> dict:
    return fleet.fleet_view(g.current_user, sees_all=is_fleet_operator(g.current_user))


# --- Looking ------------------------------------------------------------------------------------


@demo_fleet_bp.get("/public")
@rate_limit("demo_fleet_public", 90, 60)
def get_public_fleet():
    """The moving fleet for the home page: no drivers, no bookings, no places of running trips."""
    return jsonify(fleet.public_view()), 200


@demo_fleet_bp.get("/units/<unit_id>/route")
@rate_limit("demo_fleet_route", 90, 60)
def get_patrol_route(unit_id: str):
    """The road that a free ambulance follows, to show it on the map. Empty while it is on a trip."""
    return jsonify(fleet.patrol_route(unit_id)), 200


@demo_fleet_bp.get("")
@require_auth()
def get_fleet():
    """All demo ambulances now. The browser works out distances itself, so no address ever contains a position."""
    return jsonify(_my_view()), 200


@demo_fleet_bp.get("/options")
@require_auth()
def get_options():
    return jsonify(fleet.options()), 200


@demo_fleet_bp.post("/nearby")
@require_auth()
@rate_limit("demo_fleet_nearby", 60, 300, key_func=_viewer_id, what="searches for ambulances")
def get_nearby():
    """Free ambulances with road distance and arrival time. POST keeps the position out of addresses and logs."""
    pickup = _pickup(_body())
    if pickup is None:
        return _invalid("Choose a pickup point on the map first.")
    return jsonify({"ambulances": fleet.nearby(*pickup), "notice": fleet.NOTICE}), 200


# --- Bookings -----------------------------------------------------------------------------------


@demo_fleet_bp.get("/bookings")
@require_auth()
def list_bookings():
    operator = is_fleet_operator(g.current_user)
    answer = {"bookings": fleet.bookings(g.current_user, sees_all=operator)}
    if operator:
        answer["totals"] = fleet.trip_totals()
    return jsonify(answer), 200


@demo_fleet_bp.post("/bookings")
@require_auth(roles={ROLE_PATIENT})
@rate_limit("demo_fleet_booking", 20, 600, key_func=_viewer_id, what="demonstrations")
def create_booking():
    if g.current_user.get("role") != ROLE_PATIENT:
        return jsonify({"error": "Only a patient account can ask for a demo ambulance", "error_code": "FORBIDDEN_ROLE"}), 403
    data = _body()
    pickup = _pickup(data)
    if pickup is None:
        return _invalid("Choose a pickup point on the map first.")
    label, destination, ambulance = data.get("label") or "", data.get("destination_id"), data.get("ambulance_id")
    if not isinstance(label, str) or len(label) > 120:
        return _invalid("The name of the pickup point may have up to 120 characters.")
    if destination is not None and not isinstance(destination, str):
        return _invalid("Choose a hospital from the list.")
    if ambulance is not None and not isinstance(ambulance, str):
        return _invalid("Choose an ambulance from the list.")
    booking = fleet.book(g.current_user, *pickup, label.strip(), destination, ambulance)
    broadcaster.tell_now()
    return jsonify({"booking": booking, "notice": fleet.NOTICE}), 201


@demo_fleet_bp.post("/bookings/<booking_id>/cancel")
@require_auth()
def cancel_booking(booking_id: str):
    reason = _body().get("reason") or ""
    if not isinstance(reason, str) or len(reason) > 300:
        return _invalid("The reason may have up to 300 characters.")
    booking = fleet.cancel(g.current_user, booking_id, reason.strip(), as_admin=is_fleet_operator(g.current_user))
    broadcaster.tell_now()
    return jsonify({"booking": booking}), 200


# --- Operator -----------------------------------------------------------------------------------


def _done(log_as: str, details: dict, **answer):
    log_audit(actor_user_id=_viewer_id(), actor_role=g.current_user["role"], action=log_as, resource_type="demo_fleet", metadata=details)
    broadcaster.tell_now()
    return jsonify({**answer, "fleet": fleet.fleet_view(g.current_user, sees_all=True)}), 200


@demo_fleet_bp.post("/control")
@operator_only
def control_fleet():
    action = _body().get("action")
    if action not in ACTIONS:
        return _invalid(f"action must be one of: {', '.join(sorted(ACTIONS))}")
    result = fleet.control(action)
    return _done("DEMO_FLEET_CONTROL", result, **result)


@demo_fleet_bp.patch("/settings")
@operator_only
def change_fleet_settings():
    data = _body()
    wanted = {}
    if "size" in data:
        size = _number(data["size"], fleet.MIN_SIZE, fleet.MAX_SIZE)
        if size is None or size != int(size):
            return _invalid(f"The fleet can have {fleet.MIN_SIZE} to {fleet.MAX_SIZE} ambulances.")
        wanted["size"] = int(size)
    if "radius_km" in data:
        radius = _number(data["radius_km"], fleet.MIN_RADIUS_KM, fleet.MAX_RADIUS_KM)
        if radius is None:
            return _invalid(f"The radius can be {fleet.MIN_RADIUS_KM:g} to {fleet.MAX_RADIUS_KM:g} km.")
        wanted["radius_km"] = radius
    if "speed" in data:
        speed = _number(data["speed"], min(fleet.SPEEDS), max(fleet.SPEEDS))
        if speed not in fleet.SPEEDS:
            return _invalid(f"The speed can be one of: {', '.join(map(str, fleet.SPEEDS))}.")
        wanted["speed"] = int(speed)
    if not wanted:
        return _invalid("Send size, radius_km or speed.")
    fleet.change_settings(**wanted)
    return _done("DEMO_FLEET_SETTINGS", wanted)


@demo_fleet_bp.patch("/units/<unit_id>")
@operator_only
def change_unit(unit_id: str):
    status = _body().get("status")
    if status not in ("available", fleet.OUT_OF_SERVICE):
        return _invalid("status must be available or out_of_service.")
    fleet.set_unit_status(unit_id, status)
    return _done("DEMO_FLEET_UNIT_STATUS", {"unit": unit_id, "status": status})


@demo_fleet_bp.post("/bookings/<booking_id>/next-step")
@operator_only
def move_to_next_step(booking_id: str):
    booking = fleet.next_step(booking_id)
    return _done("DEMO_FLEET_NEXT_STEP", {"booking": booking["booking_id"], "status": booking["status"]}, booking=booking)


@demo_fleet_bp.post("/test-bookings")
@operator_only
@rate_limit("demo_fleet_test", 10, 300, key_func=_viewer_id, what="test bookings")
def create_test_bookings():
    count = _number(_body().get("count", 3), 1, fleet.MAX_TEST_BOOKINGS)
    if count is None or count != int(count):
        return _invalid(f"Start 1 to {fleet.MAX_TEST_BOOKINGS} test bookings at once.")
    made = fleet.start_test_bookings(int(count))
    return _done("DEMO_FLEET_TEST_BOOKINGS", {"count": len(made)}, bookings=made)


# --- Live connection ------------------------------------------------------------------------------


def register_demo_fleet_sockets(socketio) -> None:
    """demo_fleet_watch {token} -> a "demo_fleet" message every two seconds, made for this viewer only."""
    broadcaster.use(socketio)

    @socketio.on("demo_fleet_watch")
    def on_watch(data=None):
        token = (data if isinstance(data, dict) else {}).get("token")
        user, claims, error = authenticate_token(token if isinstance(token, str) else "")
        if error:
            emit("demo_fleet_error", {"error": "Sign in to follow the demo ambulances", "error_code": "SIGN_IN_REQUIRED"})
        elif not broadcaster.watch(request.sid, user, is_fleet_operator(user), (claims or {}).get("exp")):
            emit("demo_fleet_error", {"error": "Too many people are watching", "error_code": "TOO_MANY_VIEWERS"})

    @socketio.on("demo_fleet_leave")
    def on_leave(_data=None):
        broadcaster.leave(request.sid)
