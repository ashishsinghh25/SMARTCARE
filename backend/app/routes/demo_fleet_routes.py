"""The SIMULATED ambulance fleet around Sapthagiri NPS University (see services/demo_fleet_service.py).

These addresses never touch real units or real bookings: those are /api/ambulance/... .
"""
import math

from flask import Blueprint, g, jsonify, request

from app.middleware.auth_middleware import ROLE_PATIENT, ROLE_SUPER_ADMIN, is_super_admin, log_audit, require_auth
from app.services import demo_fleet_service as fleet
from app.utils.rate_limit import rate_limit

demo_fleet_bp = Blueprint("demo_fleet", __name__, url_prefix="/api/demo-fleet")

ACTIONS = {"start", "pause", "resume", "reset", "enable", "disable"}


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


def _viewer_id() -> str:
    return g.current_user["id"]


@demo_fleet_bp.get("")
@require_auth()
def get_fleet():
    """All demo ambulances now. The browser works out distances itself, so no address ever contains a position."""
    return jsonify(fleet.fleet_view(g.current_user, sees_all=is_super_admin(g.current_user))), 200


@demo_fleet_bp.get("/options")
@require_auth()
def get_options():
    return jsonify(fleet.options()), 200


@demo_fleet_bp.get("/bookings")
@require_auth()
def list_bookings():
    return jsonify({"bookings": fleet.bookings(g.current_user, sees_all=is_super_admin(g.current_user))}), 200


@demo_fleet_bp.post("/bookings")
@require_auth(roles={ROLE_PATIENT})
@rate_limit("demo_fleet_booking", 20, 600, key_func=_viewer_id, what="demonstrations")
def create_booking():
    if g.current_user.get("role") != ROLE_PATIENT:
        return jsonify({"error": "Only a patient account can ask for a demo ambulance", "error_code": "FORBIDDEN_ROLE"}), 403
    data = request.get_json(silent=True) or {}
    lat, lng = _number(data.get("lat"), -90, 90), _number(data.get("lng"), -180, 180)
    if lat is None or lng is None:
        return _invalid("Choose a pickup point on the map first.")
    label, destination = data.get("label") or "", data.get("destination_id")
    if not isinstance(label, str) or len(label) > 120:
        return _invalid("The name of the pickup point may have up to 120 characters.")
    if destination is not None and not isinstance(destination, str):
        return _invalid("Choose a hospital from the list.")
    booking = fleet.book(g.current_user, round(lat, 6), round(lng, 6), label.strip(), destination)
    return jsonify({"booking": booking, "notice": fleet.NOTICE}), 201


@demo_fleet_bp.post("/bookings/<booking_id>/cancel")
@require_auth()
def cancel_booking(booking_id: str):
    reason = (request.get_json(silent=True) or {}).get("reason") or ""
    if not isinstance(reason, str) or len(reason) > 300:
        return _invalid("The reason may have up to 300 characters.")
    booking = fleet.cancel(g.current_user, booking_id, reason.strip(), as_admin=is_super_admin(g.current_user))
    return jsonify({"booking": booking}), 200


def _log(action: str, metadata: dict) -> None:
    log_audit(actor_user_id=_viewer_id(), actor_role=g.current_user["role"], action=action, resource_type="demo_fleet", metadata=metadata)


@demo_fleet_bp.post("/control")
@require_auth(roles={ROLE_SUPER_ADMIN})
def control_fleet():
    action = (request.get_json(silent=True) or {}).get("action")
    if action not in ACTIONS:
        return _invalid(f"action must be one of: {', '.join(sorted(ACTIONS))}")
    result = fleet.control(action)
    _log("DEMO_FLEET_CONTROL", result)
    return jsonify({**result, "fleet": fleet.fleet_view(g.current_user, sees_all=True)}), 200


@demo_fleet_bp.patch("/settings")
@require_auth(roles={ROLE_SUPER_ADMIN})
def change_fleet_settings():
    data = request.get_json(silent=True) or {}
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
    _log("DEMO_FLEET_SETTINGS", wanted)
    return jsonify({"fleet": fleet.fleet_view(g.current_user, sees_all=True)}), 200
