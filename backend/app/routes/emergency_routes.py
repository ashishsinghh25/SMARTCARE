from datetime import datetime, timezone
import math
import threading
import time
import uuid

from flask import Blueprint, g, jsonify, request
from flask_socketio import emit, join_room, leave_room
from sqlalchemy import update

from app.db.models import (
    AmbulanceBooking,
    AmbulanceBookingEvent,
    AmbulanceDriver,
    AmbulanceLocation,
    AmbulanceProvider,
    AmbulanceTrackingSession,
    AmbulanceUnit,
    Hospital,
    HospitalAdmin,
    HospitalEmergencyService,
    LocationUpdate,
    UserAccount,
)
from app.db.session import get_db_session
from app.middleware.auth_middleware import (
    ROLE_AMBULANCE_DRIVER,
    ROLE_HOSPITAL_ADMIN,
    ROLE_PATIENT,
    ROLE_STAFF,
    ROLE_SUPER_ADMIN,
    authenticate_token,
    has_role,
    is_ambulance_driver,
    is_super_admin,
    log_audit,
    require_auth,
)
from app.db.demo_identity import SIMULATED_STATUS
from app.models.schemas import DATA_LIVE, DATA_SIMULATED
from app.services import ambulance_tracking_service as tracking
from app.services.data_classification import SIMULATED_VERIFICATION_ERROR, is_simulated_document
from app.utils.rate_limit import rate_limit
from app.services.access_control import (
    can_control_trip,
    can_operate_ambulance,
    can_run_trip_simulation,
    can_view_trip,
    for_viewer,
    managed_hospital_ids,
    resolve_sql_hospital_id,
    trip_hospital_ids,
)
from app.services.firebase_service import firebase_gw, utc_now_iso
from app.services.osm_service import haversine_km
from app.services.partner_service import notify_admins
from app.services.user_service import get_user

emergency_bp = Blueprint("emergency", __name__, url_prefix="/api")

# Socket.IO rooms for the legacy SOS dispatch feed. They carry patient names, pickup GPS and notes,
# so they are per hospital (plus one for super admins) and only joinable after authentication.
DISPATCH_ALL_ROOM = "fleet:dispatch:all"
# Roles that work with ambulances; each endpoint additionally checks ownership of the unit/trip.
FLEET_ROLES = {ROLE_AMBULANCE_DRIVER, ROLE_STAFF, ROLE_HOSPITAL_ADMIN, ROLE_SUPER_ADMIN}


def dispatch_room_for_hospital(hospital_id: str) -> str:
    return f"fleet:dispatch:hospital:{hospital_id}"


def _dispatch_rooms_for_trip(trip: dict) -> list[str]:
    rooms = [DISPATCH_ALL_ROOM]
    if trip.get("hospital_id"):
        rooms.append(dispatch_room_for_hospital(trip["hospital_id"]))
    return rooms

VALID_TRIP_STATUSES = {
    "requested",
    "searching",
    "assigned",
    "accepted",
    "en_route_to_patient",
    "patient_picked_up",
    "en_route_to_hospital",
    "completed",
    "cancelled",
}

VALID_BOOKING_TYPES = {
    "accident",
    "cardiac_emergency",
    "breathing_difficulty",
    "pregnancy_emergency",
    "general_medical_emergency",
    "other",
}

BOOKING_STATUS_TRANSITIONS = {
    "requested": {"accepted", "rejected", "cancelled"},
    "accepted": {"on_the_way", "cancelled"},
    "on_the_way": {"arrived", "cancelled"},
    "arrived": {"patient_picked_up", "cancelled"},
    "patient_picked_up": {"reached_hospital", "cancelled"},
    "reached_hospital": {"completed", "cancelled"},
    "rejected": set(),
    "cancelled": set(),
    "completed": set(),
}

STATUS_LABELS = {
    "requested": "SOS Signal Received",
    "searching": "Locating Nearest EMS Unit",
    "assigned": "Ambulance Assigned",
    "accepted": "Crew Accepted Dispatch",
    "en_route_to_patient": "En Route to Patient",
    "patient_picked_up": "Patient Onboard — Vitals Stabilized",
    "en_route_to_hospital": "En Route to Hospital ER",
    "completed": "Arrived at Hospital ER",
    "cancelled": "Dispatch Cancelled",
}

_SIM_THREADS: dict[str, threading.Event] = {}
_SIM_LOCK = threading.Lock()


def _road_distance_and_eta(lat1: float, lng1: float, lat2: float, lng2: float) -> tuple[float, int]:
    # Approximate urban road factor (1.35x straight line) when Google Routes API key is absent
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    straight = 2 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1 - a)))
    road_km = round(straight * 1.35, 2)
    eta_mins = max(1, int(round((road_km / 30.0) * 60))) if road_km < 1.5 else max(3, int(round((road_km / 28.0) * 60)))
    return road_km, eta_mins


def _bearing_deg(lat1: float, lng1: float, lat2: float, lng2: float) -> int:
    if abs(lat2 - lat1) < 1e-7 and abs(lng2 - lng1) < 1e-7:
        return 0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lng2 - lng1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    brng = math.degrees(math.atan2(y, x))
    return int(round((brng + 360) % 360))


def _build_route_waypoints(lat1: float, lng1: float, lat2: float, lng2: float, steps: int = 14) -> list[dict]:
    """Generate smooth urban corridor waypoints between two coordinates."""
    pts = []
    dlat = lat2 - lat1
    dlng = lng2 - lng1
    # Perpendicular slight curve offset to mimic street grid turns
    perp_lat = -dlng * 0.14
    perp_lng = dlat * 0.14
    for i in range(steps + 1):
        t = i / steps
        curve = math.sin(t * math.pi)
        pts.append(
            {
                "lat": round(lat1 + dlat * t + perp_lat * curve, 6),
                "lng": round(lng1 + dlng * t + perp_lng * curve, 6),
            }
        )
    return pts


def _append_timeline(trip: dict, status: str, note: str | None = None) -> list[dict]:
    timeline = list(trip.get("timeline") or [])
    if timeline and timeline[-1].get("status") == status:
        return timeline
    timeline.append(
        {
            "status": status,
            "label": STATUS_LABELS.get(status, status.replace("_", " ").title()),
            "note": note,
            "timestamp": utc_now_iso(),
        }
    )
    return timeline


def _stop_sim_thread(trip_id: str) -> None:
    with _SIM_LOCK:
        ev = _SIM_THREADS.pop(trip_id, None)
        if ev:
            ev.set()


def _emit_location_and_status(trip: dict, ambulance_id: str, lat: float, lng: float, speed_kmh: float, heading_deg: int, gps_source: str, gps_label: str, updated_at: str) -> None:
    from app import socketio

    payload = {
        "trip_id": trip["id"],
        "ambulance_id": ambulance_id,
        "lat": float(lat),
        "lng": float(lng),
        "speed_kmh": round(float(speed_kmh), 1),
        "heading_deg": int(heading_deg),
        "eta_minutes": trip.get("eta_minutes"),
        "road_distance_km": trip.get("road_distance_km"),
        "status": trip.get("status"),
        "gps_source": gps_source,
        "gps_label": gps_label,
        "updated_at": updated_at,
    }
    socketio.emit("ambulance_location_update", payload, to=f"trip:{trip['id']}")
    if not is_simulated_document(get_user(trip.get("patient_user_id"))):
        # Demo hospitals have a public password: they follow a non-demo patient's demonstration only roughly (about 1 km).
        payload = {**payload, "lat": round(payload["lat"], 2), "lng": round(payload["lng"], 2)}
    for room in _dispatch_rooms_for_trip(trip):
        socketio.emit("ambulance_location_update", payload, to=room)


def _emit_trip_status(trip: dict) -> None:
    from app import socketio

    payload = {
        "trip_id": trip["id"],
        "status": trip["status"],
        "eta_minutes": trip.get("eta_minutes"),
        "road_distance_km": trip.get("road_distance_km"),
        "timeline": trip.get("timeline", []),
        "tracking_active": trip.get("tracking_active", True),
        "updated_at": utc_now_iso(),
    }
    socketio.emit("trip_status_update", payload, to=f"trip:{trip['id']}")
    for room in _dispatch_rooms_for_trip(trip):
        socketio.emit("trip_status_update", payload, to=room)


def _release_unit(ambulance_id: str) -> None:
    """The registry row of an ambulance is free again after its SOS trip."""
    with get_db_session() as db:
        unit = db.get(AmbulanceUnit, ambulance_id)
        if unit:
            unit.is_available = True
            unit.current_trip_id = None
            unit.destination_hospital_name = ""


def _advance_trip_simulation_step(trip_id: str) -> dict | None:
    trip = firebase_gw.store.get_doc("trips", trip_id)
    if not trip or trip.get("status") in {"completed", "cancelled"}:
        return trip

    r1 = trip.get("route_to_patient") or []
    r2 = trip.get("route_to_hospital") or []
    full_route = r1 + r2[1:] if (r1 and r2) else (r1 or r2)
    if not full_route:
        return trip

    step = int(trip.get("sim_step") or 0) + 1
    leg1_end = max(0, len(r1) - 1)

    if step >= len(full_route) - 1:
        # Arrived at hospital ER
        final_pt = full_route[-1]
        prev_lat = float(trip.get("ambulance_lat") or final_pt["lat"])
        prev_lng = float(trip.get("ambulance_lng") or final_pt["lng"])
        heading = _bearing_deg(prev_lat, prev_lng, final_pt["lat"], final_pt["lng"])
        updated_at = utc_now_iso()
        note = (
            f"DEMO handover at {trip['hospital_name']}"
            if trip.get("hospital_name") and r2
            else "DEMO ambulance reached the pickup point (no demo hospital with coordinates to continue to)"
        )
        timeline = _append_timeline(trip, "completed", note)
        updated_trip = firebase_gw.store.set_doc(
            "trips",
            trip_id,
            {
                "ambulance_lat": final_pt["lat"],
                "ambulance_lng": final_pt["lng"],
                "speed_kmh": 0,
                "heading_deg": heading,
                "road_distance_km": 0.0,
                "eta_minutes": 0,
                "sim_step": len(full_route) - 1,
                "status": "completed",
                "tracking_active": False,
                "simulation_running": False,
                "timeline": timeline,
                "last_location_update": updated_at,
            },
            merge=True,
        )
        firebase_gw.store.set_doc(
            "ambulances",
            trip["ambulance_id"],
            {
                "lat": final_pt["lat"],
                "lng": final_pt["lng"],
                "speed_kmh": 0,
                "heading_deg": heading,
                "is_available": True,
                "current_trip_id": None,
                "last_location_update": updated_at,
            },
            merge=True,
        )
        _release_unit(trip["ambulance_id"])
        firebase_gw.store.set_doc("emergency_requests", trip["emergency_request_id"], {"status": "completed"}, merge=True)
        _emit_location_and_status(updated_trip, trip["ambulance_id"], final_pt["lat"], final_pt["lng"], 0, heading, "simulated_demo", "DEMO / SIMULATED", updated_at)
        _emit_trip_status(updated_trip)
        _stop_sim_thread(trip_id)
        return updated_trip

    pt = full_route[step]
    prev_lat = float(trip.get("ambulance_lat") or pt["lat"])
    prev_lng = float(trip.get("ambulance_lng") or pt["lng"])
    heading = _bearing_deg(prev_lat, prev_lng, pt["lat"], pt["lng"])

    new_status = trip.get("status", "assigned")
    timeline = list(trip.get("timeline") or [])
    if step == 1 and new_status in {"assigned", "accepted"}:
        new_status = "en_route_to_patient"
        timeline = _append_timeline(trip, "en_route_to_patient", "Siren active — navigating to patient GPS")
    elif step == leg1_end and leg1_end > 0:
        new_status = "patient_picked_up"
        timeline = _append_timeline(trip, "patient_picked_up", "EMT onboarded patient & transmitted vitals")
    elif step > leg1_end and new_status in {"patient_picked_up", "en_route_to_patient", "assigned", "accepted"}:
        new_status = "en_route_to_hospital"
        timeline = _append_timeline(trip, "en_route_to_hospital", f"Priority corridor to {trip.get('hospital_name') or 'Hospital ER'}")

    # Compute remaining distance & ETA to current leg target
    if step <= leg1_end:
        target_lat = float(trip.get("patient_lat") or pt["lat"])
        target_lng = float(trip.get("patient_lng") or pt["lng"])
    else:
        target_lat = float(trip.get("hospital_lat") or pt["lat"])
        target_lng = float(trip.get("hospital_lng") or pt["lng"])

    dist_km, eta_mins = _road_distance_and_eta(pt["lat"], pt["lng"], target_lat, target_lng)
    speed_kmh = 38.0 + ((step * 7) % 16)
    updated_at = utc_now_iso()

    updated_trip = firebase_gw.store.set_doc(
        "trips",
        trip_id,
        {
            "ambulance_lat": pt["lat"],
            "ambulance_lng": pt["lng"],
            "speed_kmh": speed_kmh,
            "heading_deg": heading,
            "road_distance_km": dist_km,
            "eta_minutes": eta_mins,
            "sim_step": step,
            "status": new_status,
            "timeline": timeline,
            "last_location_update": updated_at,
        },
        merge=True,
    )
    firebase_gw.store.set_doc(
        "ambulances",
        trip["ambulance_id"],
        {
            "lat": pt["lat"],
            "lng": pt["lng"],
            "speed_kmh": speed_kmh,
            "heading_deg": heading,
            "gps_source": "simulated_demo",
            "gps_label": "DEMO / SIMULATED",
            "last_location_update": updated_at,
        },
        merge=True,
    )
    firebase_gw.store.rtdb_set(
        f"ambulance_locations/{trip['ambulance_id']}",
        {
            "lat": pt["lat"],
            "lng": pt["lng"],
            "speed_kmh": speed_kmh,
            "heading_deg": heading,
            "gps_source": "simulated_demo",
            "gps_label": "DEMO / SIMULATED",
            "updated_at": updated_at,
        },
    )
    firebase_gw.store.add_doc(
        "tracking_history",
        {"trip_id": trip_id, "ambulance_id": trip["ambulance_id"], "lat": pt["lat"], "lng": pt["lng"], "gps_source": "simulated_demo"},
    )
    if new_status != trip.get("status"):
        firebase_gw.store.set_doc("emergency_requests", trip["emergency_request_id"], {"status": new_status}, merge=True)
        _emit_trip_status(updated_trip)

    _emit_location_and_status(updated_trip, trip["ambulance_id"], pt["lat"], pt["lng"], speed_kmh, heading, "simulated_demo", "DEMO / SIMULATED", updated_at)
    return updated_trip


def _mask_phone(phone: str, reveal: bool = False) -> str:
    s = (phone or "").strip()
    if not s:
        return "Information not available"
    if reveal:
        return s
    if len(s) <= 4:
        return "••••"
    return f"{'•' * max(4, len(s) - 4)}{s[-4:]}"


def _valid_gps_coords(lat, lng) -> tuple[float, float] | None:
    try:
        la = float(lat)
        ln = float(lng)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(la) and math.isfinite(ln)):
        return None
    if not (-90.0 <= la <= 90.0 and -180.0 <= ln <= 180.0):
        return None
    return la, ln


def _record_booking_event(
    db,
    booking: AmbulanceBooking,
    *,
    actor_user_id: str | None,
    actor_role: str,
    new_status: str,
    note: str = "",
) -> None:
    db.add(
        AmbulanceBookingEvent(
            id=f"bev-{uuid.uuid4().hex[:12]}",
            booking_id=booking.id,
            actor_user_id=actor_user_id,
            actor_role=actor_role,
            from_status=booking.status,
            to_status=new_status,
            note=note[:1000],
        )
    )
    booking.status = new_status


def _booking_payload(db, booking: AmbulanceBooking, *, include_history: bool = True) -> dict:
    hospital = db.get(Hospital, booking.destination_hospital_id)
    unit = db.get(AmbulanceUnit, booking.ambulance_id) if booking.ambulance_id else None
    driver = db.get(AmbulanceDriver, booking.driver_id) if booking.driver_id else None
    location = (
        db.query(AmbulanceLocation).filter(AmbulanceLocation.ambulance_id == unit.id).first()
        if unit
        else None
    )
    payload = {
        "id": booking.id,
        "booking_id": booking.booking_code,
        "emergency_type": booking.emergency_type,
        "pickup_lat": booking.pickup_lat,
        "pickup_lng": booking.pickup_lng,
        "pickup_address": booking.pickup_address,
        "destination_hospital_id": booking.destination_hospital_id,
        "destination_hospital_name": hospital.name if hospital else "Hospital information unavailable",
        "hospital_name": hospital.name if hospital else "Hospital information unavailable",
        "hospital_lat": hospital.latitude if hospital else None,
        "hospital_lng": hospital.longitude if hospital else None,
        "ambulance_id": unit.id if unit else None,
        "vehicle_number": unit.vehicle_number if unit else None,
        "ambulance_type": unit.ambulance_type if unit else None,
        "ambulance_lat": location.latitude if location else (unit.current_lat if unit else None),
        "ambulance_lng": location.longitude if location else (unit.current_lng if unit else None),
        "driver_id": driver.id if driver else None,
        "driver_name": driver.full_name if driver else None,
        "status": booking.status,
        "dispatch_confirmed": booking.status in {
            "accepted",
            "on_the_way",
            "arrived",
            "patient_picked_up",
            "reached_hospital",
            "completed",
        } and bool(booking.driver_id and booking.ambulance_id),
        "cancellation_reason": booking.cancellation_reason or None,
        "gps_label": location.gps_label if location else "Awaiting verified driver GPS",
        "gps_source": location.gps_source if location else None,
        "created_at": booking.created_at.isoformat() if booking.created_at else None,
        "updated_at": booking.updated_at.isoformat() if booking.updated_at else None,
        "accepted_at": booking.accepted_at.isoformat() if booking.accepted_at else None,
        "completed_at": booking.completed_at.isoformat() if booking.completed_at else None,
    }
    if include_history:
        payload["history"] = [
            {
                "status": event.to_status,
                "from_status": event.from_status,
                "note": event.note,
                "created_at": event.created_at.isoformat() if event.created_at else None,
            }
            for event in db.query(AmbulanceBookingEvent)
            .filter(AmbulanceBookingEvent.booking_id == booking.id)
            .order_by(AmbulanceBookingEvent.created_at.asc())
            .all()
        ]
    return payload


def _registered_driver(db, user_id: str, *, require_verified: bool = True) -> AmbulanceDriver | None:
    user_row = db.get(UserAccount, user_id)
    user = None
    if user_row:
        user = {"role": user_row.role, "approved_roles": user_row.approved_roles, **(user_row.extra_data or {})}
        user["role"] = user_row.role  # the column always wins over extra data
    if not user or not is_ambulance_driver(user):
        return None
    driver = (
        db.query(AmbulanceDriver)
        .filter(AmbulanceDriver.user_id == user_id)
        .order_by(AmbulanceDriver.is_verified.desc(), AmbulanceDriver.created_at.desc())
        .first()
    )
    if not driver or not driver.is_active:
        return None
    if require_verified and not driver.is_verified:
        return None
    return driver


def _genuine_unit_location(db, unit: AmbulanceUnit):
    if unit.is_mock_data or not unit.is_verified or unit.verification_status != "verified":
        return None
    if not unit.driver_id:
        return None
    driver = db.get(AmbulanceDriver, unit.driver_id)
    if not driver or not driver.is_active or not driver.is_verified or not driver.user_id:
        return None
    if unit.provider_id:
        provider = db.get(AmbulanceProvider, unit.provider_id)
        if not provider or not provider.is_verified or provider.is_mock_data:
            return None

    loc = db.query(AmbulanceLocation).filter(AmbulanceLocation.ambulance_id == unit.id).first()
    if not loc or loc.gps_source not in {"browser_gps", "real_android_gps"}:
        return None
    updated_at = loc.updated_at
    if not updated_at:
        return None
    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=timezone.utc)
    if (datetime.now(timezone.utc) - updated_at).total_seconds() > 600:
        return None
    return loc


def _hospital_ids_for_user(db, user: dict) -> set[str]:
    ids = set()
    direct_id = user.get("hospital_id")
    if direct_id and db.get(Hospital, direct_id):
        ids.add(direct_id)
    rows = db.query(HospitalAdmin).filter(
        HospitalAdmin.user_id == user.get("id"),
        HospitalAdmin.is_active.is_(True),
    ).all()
    ids.update(row.hospital_id for row in rows)
    # Both ID forms (store hosp-N and SQL hfr-hosp-N) of the hospitals the user administers or works for.
    ids |= trip_hospital_ids(user)
    return ids


def _booking_viewer(db, user: dict | None, booking: AmbulanceBooking) -> str | None:
    """Who may see a booking's live tracking: the owning patient, the assigned driver, the destination
    hospital's administrators/staff (not other drivers) and super admins. None = nobody else."""
    if not user:
        return None
    if is_super_admin(user):
        return "admin"
    if booking.patient_user_id == user.get("id"):
        return "patient"
    if is_ambulance_driver(user):
        driver = _registered_driver(db, user.get("id", ""), require_verified=False)
        return "driver" if (driver and booking.driver_id == driver.id) else None
    if (has_role(user, ROLE_HOSPITAL_ADMIN) or has_role(user, ROLE_STAFF)) and (
        booking.destination_hospital_id in _hospital_ids_for_user(db, user)
    ):
        return "hospital"
    return None


def _current_user_id() -> str:
    return g.current_user["id"]


def _optional_number(data: dict, key: str, low: float, high: float) -> tuple[float | None, str | None]:
    value = data.get(key)
    if value is None or value == "":
        return None, None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None, f"{key} must be numeric"
    if not math.isfinite(number) or not low <= number <= high:
        return None, f"{key} must be between {low:g} and {high:g}"
    return number, None


def _tracking_session_for(db, booking: AmbulanceBooking, driver_user_id: str) -> AmbulanceTrackingSession:
    session = db.query(AmbulanceTrackingSession).filter(AmbulanceTrackingSession.trip_id == booking.id).first()
    if session is None:  # accept always creates one; this covers bookings accepted by older code
        session = AmbulanceTrackingSession(
            id=f"atrk-{uuid.uuid4().hex[:12]}",
            trip_id=booking.id,
            ambulance_id=booking.ambulance_id,
            driver_user_id=driver_user_id,
            patient_user_id=booking.patient_user_id,
            hospital_id=booking.destination_hospital_id,
            status=booking.status,
            tracking_active=True,
        )
        db.add(session)
        db.flush()
    return session


def _assigned_active_booking(db, booking_id: str):
    """(driver, booking, error response) for a GPS push by the assigned verified driver."""
    driver = _registered_driver(db, g.current_user["id"])
    booking = db.get(AmbulanceBooking, booking_id)
    if not booking:
        return None, None, (jsonify({"error": "Booking not found"}), 404)
    if not driver or booking.driver_id != driver.id:
        return None, None, (
            jsonify({"error": "Only the assigned verified driver can share this booking's location", "error_code": "FORBIDDEN_OWNERSHIP"}),
            403,
        )
    if booking.status not in tracking.ACTIVE_BOOKING_STATUSES:
        return None, None, (
            jsonify({"error": "Tracking has ended for this booking", "error_code": "TRACKING_ENDED", "status": booking.status}),
            409,
        )
    return driver, booking, None


BOOKING_MESSAGES = {
    "accepted": ("Ambulance confirmed", "A verified driver accepted your booking."),
    "on_the_way": ("Ambulance on the way", "The driver is on the way to you."),
    "arrived": ("Ambulance has arrived", "The ambulance is at the pickup place."),
    "patient_picked_up": ("On the way to the hospital", "The ambulance left for the hospital."),
    "reached_hospital": ("Hospital reached", "The ambulance reached the hospital."),
    "completed": ("Ambulance trip completed", "The trip is finished."),
    "rejected": ("No ambulance for this booking", "The booking was not accepted. In an emergency call 112."),
    "cancelled": ("Ambulance booking cancelled", "The driver cancelled the booking. In an emergency call 112."),
}


def _notify_booking_patient(booking_id: str, status: str | None) -> None:
    """One message under the bell for each step that somebody else made."""
    message = BOOKING_MESSAGES.get(status or "")
    doc_id = f"amb-{booking_id}-{status}"
    if not message or firebase_gw.store.get_doc("notifications", doc_id):
        return
    with get_db_session() as db:
        booking = db.get(AmbulanceBooking, booking_id)
        patient_user_id = booking.patient_user_id if booking else None
    if not patient_user_id or (getattr(g, "current_user", None) or {}).get("id") == patient_user_id:
        return
    firebase_gw.store.add_doc(
        "notifications",
        {"user_id": patient_user_id, "category": "ambulance", "title": message[0], "body": message[1], "resource_id": booking_id, "is_read": False},
        doc_id=doc_id,
    )


def _emit_booking_update(booking_id: str, payload: dict, *, new_request: bool = False) -> None:
    from app import socketio

    socketio.emit("ambulance_booking_update", {"booking": payload}, to=f"ambulance_booking:{booking_id}")
    _notify_booking_patient(booking_id, payload.get("status"))
    if new_request:
        socketio.emit("new_ambulance_booking", {"booking_id": booking_id}, to="ambulance:drivers")


def _collect_unified_ambulances(
    *,
    include_mock: bool = True,
    verified_only: bool = False,
    reveal_contact: bool = False,
    user_lat: float | None = None,
    user_lng: float | None = None,
    radius_km: float | None = None,
) -> list[dict]:
    """Merge SQLAlchemy ambulances/providers/drivers with real-time store telemetry."""
    fb_by_id = {a["id"]: a for a in firebase_gw.store.query("ambulances")}
    results = []
    seen_ids = set()

    with get_db_session() as db:
        units = db.query(AmbulanceUnit).all()
        provs = {p.id: p for p in db.query(AmbulanceProvider).all()}
        drvs = {d.id: d for d in db.query(AmbulanceDriver).all()}
        locs = {l.ambulance_id: l for l in db.query(AmbulanceLocation).all()}

        for u in units:
            seen_ids.add(u.id)
            if not include_mock and u.is_mock_data:
                continue
            prov = provs.get(u.provider_id) if u.provider_id else None
            drv = drvs.get(u.driver_id) if u.driver_id else None
            loc = locs.get(u.id)
            fb = fb_by_id.get(u.id, {})

            lat = fb.get("lat") if fb.get("lat") is not None else (loc.latitude if loc else u.current_lat)
            lng = fb.get("lng") if fb.get("lng") is not None else (loc.longitude if loc else u.current_lng)
            last_upd = fb.get("last_location_update") or (u.last_gps_update.isoformat() if u.last_gps_update else None)
            is_avail = fb.get("is_available") if "is_available" in fb else u.is_available
            gps_source = fb.get("gps_source") or (loc.gps_source if loc else u.gps_source)
            gps_label = fb.get("gps_label") or (loc.gps_label if loc else "AWAITING REAL GPS")
            provider_verified = bool(prov.is_verified) if prov else bool(u.is_verified)
            is_ver = bool(u.is_verified or provider_verified)

            if verified_only and not is_ver:
                continue

            dist_km = None
            eta_mins = None
            if user_lat is not None and user_lng is not None:
                if lat is not None and lng is not None:
                    road_km, eta_mins = _road_distance_and_eta(user_lat, user_lng, float(lat), float(lng))
                    dist_km = round(road_km / 1.35, 2)
                    if radius_km is not None and radius_km > 0 and dist_km > radius_km:
                        continue
                elif radius_km is not None:
                    continue

            raw_phone = u.contact_phone or (drv.phone if drv else "") or (prov.contact_phone if prov else "")
            results.append(
                {
                    "id": u.id,
                    "vehicle_number": u.vehicle_number,
                    "ambulance_type": u.ambulance_type,
                    "station_area": u.station_area or "Information not available",
                    "provider_id": u.provider_id,
                    "hospital_id": u.hospital_id,
                    "service_provider_name": u.service_provider_name or (prov.organization_name if prov else "Independent Provider"),
                    "provider_verified": provider_verified,
                    "verification_status": u.verification_status or ("verified" if is_ver else "pending_verification"),
                    "is_verified": is_ver and not u.is_mock_data,
                    "is_mock_data": bool(u.is_mock_data),
                    "is_simulated": bool(u.is_mock_data),
                    "data_classification_label": "SIMULATED DEMO" if u.is_mock_data else ("VERIFIED" if is_ver else "UNVERIFIED"),
                    "driver_id": u.driver_id,
                    "driver_name": fb.get("driver_name") or (drv.full_name if drv else "Driver Assigned On Dispatch"),
                    "driver_phone": _mask_phone(raw_phone, reveal=reveal_contact),
                    "has_contact_phone": bool(raw_phone),
                    "equipment": u.equipment or [],
                    "is_available": bool(is_avail),
                    "current_trip_id": fb.get("current_trip_id") or u.current_trip_id,
                    "destination_hospital_name": u.destination_hospital_name or "",
                    "lat": lat,
                    "lng": lng,
                    "speed_kmh": fb.get("speed_kmh", loc.speed_kmh if loc else 0),
                    "heading_deg": fb.get("heading_deg", loc.heading_deg if loc else 0),
                    "gps_source": gps_source,
                    "gps_label": gps_label,
                    "last_gps_update": last_upd or "Information not available",
                    "distance_km": dist_km,
                    "eta_minutes": eta_mins,
                }
            )

    for aid, fb in fb_by_id.items():
        if aid in seen_ids:
            continue
        is_mock = bool(fb.get("data_classification") == DATA_SIMULATED or fb.get("gps_source") == "simulated_demo")
        if not include_mock and is_mock:
            continue
        if verified_only and not fb.get("is_verified"):
            continue
        lat, lng = fb.get("lat"), fb.get("lng")
        dist_km, eta_mins = None, None
        if user_lat is not None and user_lng is not None:
            if lat is not None and lng is not None:
                road_km, eta_mins = _road_distance_and_eta(user_lat, user_lng, float(lat), float(lng))
                dist_km = round(road_km / 1.35, 2)
                if radius_km is not None and radius_km > 0 and dist_km > radius_km:
                    continue
            elif radius_km is not None:
                continue
        results.append(
            {
                **fb,
                "service_provider_name": fb.get("service_provider_name") or "SMARTCARE Partner",
                "provider_verified": bool(fb.get("provider_verified", fb.get("is_verified", False))),
                "driver_phone": _mask_phone(fb.get("contact_phone", ""), reveal=reveal_contact),
                "is_mock_data": is_mock,
                "is_simulated": is_mock,
                "is_verified": bool(fb.get("is_verified")) and not is_mock,
                "last_gps_update": fb.get("last_location_update") or "Information not available",
                "distance_km": dist_km,
                "eta_minutes": eta_mins,
            }
        )

    if user_lat is not None and user_lng is not None:
        results.sort(key=lambda x: (x["distance_km"] is None, x["distance_km"] if x["distance_km"] is not None else 99999))
    return results


def _signed_in_caller() -> dict | None:
    """The account behind the request, or None. A public endpoint must check the token, not only see one."""
    header = request.headers.get("Authorization", "")
    return _resolve_socket_user(header[7:].strip()) if header.startswith("Bearer ") else None


def _for_anonymous(ambulance: dict) -> dict:
    """A vehicle as anyone on the internet may see it: no driver, no trip and no live position of a real unit."""
    out = {k: v for k, v in ambulance.items() if k != "contact_phone"}
    if any(c.isdigit() for c in out.get("driver_phone") or ""):
        out["driver_phone"] = _mask_phone(out["driver_phone"])
    if out.get("is_simulated"):
        return out
    for private in ("driver_id", "driver_name", "current_trip_id", "destination_hospital_name", "lat", "lng", "speed_kmh", "heading_deg"):
        out[private] = None
    if out.get("distance_km") is not None:
        out["distance_km"] = float(round(out["distance_km"]))
    return out


def _for_signed_in(user: dict | None, ambulance: dict) -> dict:
    """A vehicle as this account may see it. A free ambulance can be found and phoned by everyone who is
    signed in. One that is on somebody's trip shows where that person is, so only verified ambulance and
    hospital teams see it, and never a demo account (its password is public)."""
    if user is None:
        return _for_anonymous(ambulance)
    free = ambulance.get("is_available") and not ambulance.get("current_trip_id")
    team = user.get("role") in FLEET_ROLES and user.get("is_verified") and not is_simulated_document(user)
    return ambulance if ambulance.get("is_simulated") or free or team else _for_anonymous(ambulance)


@emergency_bp.get("/emergency/fleet/public")
def public_fleet_preview():
    """Public fleet and verified emergency hospitals for a map preview, without personal details of drivers."""
    include_mock = request.args.get("include_mock", "true").lower() != "false"
    safe_ambs = [_for_anonymous(a) for a in _collect_unified_ambulances(include_mock=include_mock, reveal_contact=False)]
    hospitals = firebase_gw.store.query("hospitals", [("emergency_services", "==", True), ("is_verified", "==", True)])
    safe_hosps = [
        {
            "id": h["id"],
            "name": h["name"],
            "lat": h.get("lat"),
            "lng": h.get("lng"),
            "city": h.get("city"),
            "facilities": h.get("facilities", []),
        }
        for h in hospitals
    ]
    return jsonify(
        {
            "ambulances": safe_ambs,
            "hospitals": safe_hosps,
            "disclaimer": "Only registered SMARTCARE/partner units are shown. No government 108 live GPS feed integration is claimed without authorization.",
        }
    ), 200


@emergency_bp.get("/ambulance/driver/me")
@require_auth(roles={ROLE_AMBULANCE_DRIVER})
def get_my_ambulance_driver():
    with get_db_session() as db:
        driver = db.query(AmbulanceDriver).filter(AmbulanceDriver.user_id == g.current_user["id"]).first()
        if not driver:
            return jsonify({"driver": None, "ambulances": [], "verification_required": True}), 200
        units = db.query(AmbulanceUnit).filter(AmbulanceUnit.driver_id == driver.id).all()
        return jsonify(
            {
                "driver": {
                    "id": driver.id,
                    "full_name": driver.full_name,
                    "verification_status": driver.verification_status,
                    "is_verified": driver.is_verified,
                    "is_active": driver.is_active,
                },
                "ambulances": [
                    {
                        "id": unit.id,
                        "vehicle_number": unit.vehicle_number,
                        "is_available": unit.is_available,
                        "is_mock_data": unit.is_mock_data,
                        "is_verified": unit.is_verified,
                    }
                    for unit in units
                ],
                "verification_required": not driver.is_verified,
            }
        ), 200


@emergency_bp.get("/ambulance/bookings/options")
@require_auth(roles={ROLE_PATIENT})
def get_ambulance_booking_options():
    lat = request.args.get("lat", type=float)
    lng = request.args.get("lng", type=float)
    if (lat is None) != (lng is None) or (lat is not None and not _valid_gps_coords(lat, lng)):
        return jsonify({"error": "Provide both valid pickup coordinates or neither"}), 422

    hospitals = []
    ambulances = []
    with get_db_session() as db:
        hospital_rows = (
            db.query(Hospital)
            .filter(
                Hospital.is_mock_data.is_(False),
                Hospital.is_verified.is_(True),
                Hospital.latitude.is_not(None),
                Hospital.longitude.is_not(None),
            )
            .order_by(Hospital.name.asc())
            .all()
        )
        for hospital in hospital_rows:
            hospitals.append(
                {
                    "id": hospital.id,
                    "name": hospital.name,
                    "address": hospital.address,
                    "city": hospital.city,
                    "lat": hospital.latitude,
                    "lng": hospital.longitude,
                    "is_verified": hospital.is_verified,
                    "data_label": "GENUINE VERIFIED FACILITY",
                }
            )

        units = (
            db.query(AmbulanceUnit)
            .filter(
                AmbulanceUnit.is_available.is_(True),
                AmbulanceUnit.current_trip_id.is_(None),
                AmbulanceUnit.is_mock_data.is_(False),
            )
            .all()
        )
        for unit in units:
            location = _genuine_unit_location(db, unit)
            if not location:
                continue
            distance_km = None
            eta_minutes = None
            if lat is not None and lng is not None:
                road_km, eta_minutes = _road_distance_and_eta(lat, lng, location.latitude, location.longitude)
                distance_km = round(road_km / 1.35, 2)
            driver = db.get(AmbulanceDriver, unit.driver_id)
            provider = db.get(AmbulanceProvider, unit.provider_id) if unit.provider_id else None
            ambulances.append(
                {
                    "id": unit.id,
                    "vehicle_number": unit.vehicle_number,
                    "ambulance_type": unit.ambulance_type,
                    "service_provider_name": unit.service_provider_name or (provider.organization_name if provider else "Independent Provider"),
                    "lat": location.latitude,
                    "lng": location.longitude,
                    "distance_km": distance_km,
                    "eta_minutes": eta_minutes,
                    "is_available": True,
                    "is_verified": True,
                    "driver_name": driver.full_name if driver else "Verified driver",
                    "gps_label": location.gps_label,
                    "data_label": "GENUINE VERIFIED UNIT",
                }
            )
    ambulances.sort(key=lambda unit: (unit["distance_km"] is None, unit["distance_km"] or 0))
    return jsonify({"hospitals": hospitals, "ambulances": ambulances}), 200


@emergency_bp.route("/ambulance/bookings", methods=["GET", "POST"])
@require_auth()
def ambulance_bookings():
    if request.method == "POST":
        if g.current_user.get("role") != ROLE_PATIENT:
            return jsonify({"error": "Only patient accounts can create ambulance bookings"}), 403
        data = request.get_json(silent=True) or {}
        coords = _valid_gps_coords(data.get("pickup_lat"), data.get("pickup_lng"))
        if not coords:
            return jsonify({"error": "Valid pickup_lat and pickup_lng are required"}), 422
        pickup_address = (data.get("pickup_address") or "").strip()
        emergency_type = (data.get("emergency_type") or "").strip().lower()
        hospital_id = (data.get("destination_hospital_id") or "").strip()
        if not pickup_address or len(pickup_address) > 500:
            return jsonify({"error": "A pickup address (up to 500 characters) is required"}), 422
        if emergency_type not in VALID_BOOKING_TYPES:
            return jsonify({"error": "Select a supported emergency type"}), 422
        if not hospital_id:
            return jsonify({"error": "A destination hospital is required"}), 422

        booking_id = f"amb-booking-{uuid.uuid4().hex[:12]}"
        booking_code = f"SC-AMB-{uuid.uuid4().hex[:8].upper()}"
        with get_db_session() as db:
            existing = (
                db.query(AmbulanceBooking)
                .filter(
                    AmbulanceBooking.patient_user_id == g.current_user["id"],
                    AmbulanceBooking.status.in_(
                        {"requested", "accepted", "on_the_way", "arrived", "patient_picked_up", "reached_hospital"}
                    ),
                )
                .first()
            )
            if existing:
                return jsonify(
                    {
                        "error": "You already have an active ambulance booking.",
                        "error_code": "ACTIVE_BOOKING_EXISTS",
                        "booking_id": existing.booking_code,
                    }
                ), 409
            hospital = db.get(Hospital, hospital_id)
            if (
                not hospital
                or hospital.is_mock_data
                or not hospital.is_verified
                or hospital.latitude is None
                or hospital.longitude is None
            ):
                return jsonify({"error": "Choose a genuine verified hospital from the available list"}), 422

            booking = AmbulanceBooking(
                id=booking_id,
                booking_code=booking_code,
                patient_user_id=g.current_user["id"],
                emergency_type=emergency_type,
                pickup_lat=coords[0],
                pickup_lng=coords[1],
                pickup_address=pickup_address,
                destination_hospital_id=hospital.id,
                status="requested",
            )
            db.add(booking)
            db.flush()
            _record_booking_event(
                db,
                booking,
                actor_user_id=g.current_user["id"],
                actor_role=ROLE_PATIENT,
                new_status="requested",
                note="Request received; awaiting acceptance by a verified driver. No dispatch is confirmed yet.",
            )
            payload = _booking_payload(db, booking)

        log_audit(
            actor_user_id=g.current_user["id"],
            actor_role=ROLE_PATIENT,
            action="AMBULANCE_BOOKING_CREATED",
            resource_type="ambulance_bookings",
            resource_id=booking_id,
        )
        _emit_booking_update(booking_id, payload, new_request=True)
        return jsonify(
            {
                "booking": payload,
                "disclaimer": "This is a college project prototype, not an operational emergency dispatch service. For real emergencies in India, call 112.",
            }
        ), 201

    scope = request.args.get("scope", "")
    with get_db_session() as db:
        query = db.query(AmbulanceBooking)
        role = g.current_user.get("role")
        if role == ROLE_PATIENT:
            query = query.filter(AmbulanceBooking.patient_user_id == g.current_user["id"])
        elif role == ROLE_SUPER_ADMIN:
            pass
        elif is_ambulance_driver(g.current_user) and (scope == "driver" or role != ROLE_HOSPITAL_ADMIN):
            driver = _registered_driver(db, g.current_user["id"])
            if not driver:
                return jsonify({"bookings": [], "driver_required": True}), 200
            query = query.filter(
                (AmbulanceBooking.status == "requested")
                | (AmbulanceBooking.driver_id == driver.id)
            )
        elif role in {ROLE_HOSPITAL_ADMIN, ROLE_STAFF} and (scope == "hospital" or role == ROLE_HOSPITAL_ADMIN):
            hospital_ids = _hospital_ids_for_user(db, g.current_user)
            if not hospital_ids:
                return jsonify({"error": "This account is not linked to a hospital"}), 403
            query = query.filter(AmbulanceBooking.destination_hospital_id.in_(hospital_ids))
        else:
            return jsonify({"error": "Access denied"}), 403
        rows = query.order_by(AmbulanceBooking.created_at.desc()).all()
        return jsonify({"bookings": [_booking_payload(db, booking) for booking in rows]}), 200


@emergency_bp.post("/ambulance/bookings/<booking_id>/accept")
@require_auth(roles={ROLE_AMBULANCE_DRIVER})
def accept_ambulance_booking(booking_id: str):
    with get_db_session() as db:
        driver = _registered_driver(db, g.current_user["id"])
        if not driver:
            return jsonify({"error": "A verified, active ambulance driver profile is required"}), 403
        booking = db.get(AmbulanceBooking, booking_id)
        if not booking:
            return jsonify({"error": "Booking not found"}), 404
        if booking.status != "requested":
            return jsonify({"error": "This booking is no longer available for acceptance"}), 409

        units = (
            db.query(AmbulanceUnit)
            .filter(
                AmbulanceUnit.driver_id == driver.id,
                AmbulanceUnit.is_available.is_(True),
                AmbulanceUnit.current_trip_id.is_(None),
                AmbulanceUnit.is_mock_data.is_(False),
            )
            .all()
        )
        candidates = []
        for unit in units:
            location = _genuine_unit_location(db, unit)
            if location:
                distance, _ = _road_distance_and_eta(
                    booking.pickup_lat, booking.pickup_lng, location.latitude, location.longitude
                )
                candidates.append((distance, unit))
        candidates.sort(key=lambda candidate: candidate[0])
        if not candidates:
            return jsonify({"error": "No verified, available ambulance with recent real GPS is assigned to this driver"}), 409

        _, unit = candidates[0]
        now = datetime.now(timezone.utc)
        reserve_unit = db.execute(
            update(AmbulanceUnit)
            .where(
                AmbulanceUnit.id == unit.id,
                AmbulanceUnit.is_available.is_(True),
                AmbulanceUnit.current_trip_id.is_(None),
                AmbulanceUnit.is_mock_data.is_(False),
            )
            .values(is_available=False, current_trip_id=booking_id)
        )
        if reserve_unit.rowcount != 1:
            db.rollback()
            return jsonify({"error": "Ambulance was assigned to another booking. Refresh and retry."}), 409

        claim_booking = db.execute(
            update(AmbulanceBooking)
            .where(AmbulanceBooking.id == booking_id, AmbulanceBooking.status == "requested")
            .values(
                status="accepted",
                ambulance_id=unit.id,
                driver_id=driver.id,
                accepted_at=now,
                updated_at=now,
            )
        )
        if claim_booking.rowcount != 1:
            db.rollback()
            return jsonify({"error": "Another driver already accepted this booking"}), 409

        db.add(
            AmbulanceTrackingSession(
                id=f"atrk-{uuid.uuid4().hex[:12]}",
                trip_id=booking_id,
                request_id=None,
                ambulance_id=unit.id,
                driver_user_id=g.current_user["id"],
                patient_user_id=booking.patient_user_id,
                hospital_id=booking.destination_hospital_id,
                status="accepted",
                tracking_active=True,
            )
        )
        db.add(
            AmbulanceBookingEvent(
                id=f"bev-{uuid.uuid4().hex[:12]}",
                booking_id=booking_id,
                actor_user_id=g.current_user["id"],
                actor_role=g.current_user["role"],
                from_status="requested",
                to_status="accepted",
                note=f"Accepted by verified driver; unit {unit.vehicle_number} reserved.",
            )
        )
        db.flush()
        booking = db.get(AmbulanceBooking, booking_id)
        payload = _booking_payload(db, booking)

    log_audit(
        actor_user_id=g.current_user["id"],
        actor_role=g.current_user["role"],
        action="AMBULANCE_BOOKING_ACCEPTED",
        resource_type="ambulance_bookings",
        resource_id=booking_id,
    )
    _emit_booking_update(booking_id, payload)
    return jsonify({"booking": payload}), 200


@emergency_bp.post("/ambulance/bookings/<booking_id>/reject")
@require_auth(roles={ROLE_AMBULANCE_DRIVER})
def reject_ambulance_booking(booking_id: str):
    data = request.get_json(silent=True) or {}
    reason = (data.get("reason") or "").strip()[:1000]
    with get_db_session() as db:
        driver = _registered_driver(db, g.current_user["id"])
        if not driver:
            return jsonify({"error": "A verified, active ambulance driver profile is required"}), 403
        booking = db.get(AmbulanceBooking, booking_id)
        if not booking:
            return jsonify({"error": "Booking not found"}), 404
        if booking.status != "requested":
            return jsonify({"error": "Only a waiting request can be rejected"}), 409
        result = db.execute(
            update(AmbulanceBooking)
            .where(AmbulanceBooking.id == booking_id, AmbulanceBooking.status == "requested")
            .values(status="rejected", updated_at=datetime.now(timezone.utc))
        )
        if result.rowcount != 1:
            db.rollback()
            return jsonify({"error": "This booking was already handled"}), 409
        db.add(
            AmbulanceBookingEvent(
                id=f"bev-{uuid.uuid4().hex[:12]}",
                booking_id=booking_id,
                actor_user_id=g.current_user["id"],
                actor_role=g.current_user["role"],
                from_status="requested",
                to_status="rejected",
                note=reason,
            )
        )
        db.flush()
        booking = db.get(AmbulanceBooking, booking_id)
        payload = _booking_payload(db, booking)
    _emit_booking_update(booking_id, payload)
    return jsonify({"booking": payload}), 200


@emergency_bp.patch("/ambulance/bookings/<booking_id>/status")
@require_auth(roles={ROLE_AMBULANCE_DRIVER})
def update_ambulance_booking_status(booking_id: str):
    data = request.get_json(silent=True) or {}
    new_status = (data.get("status") or "").strip().lower()
    if new_status not in BOOKING_STATUS_TRANSITIONS:
        return jsonify({"error": "Invalid booking status"}), 422
    with get_db_session() as db:
        driver = _registered_driver(db, g.current_user["id"])
        booking = db.get(AmbulanceBooking, booking_id)
        if not booking:
            return jsonify({"error": "Booking not found"}), 404
        if not driver or booking.driver_id != driver.id:
            return jsonify({"error": "Only the assigned verified driver can update this booking"}), 403
        if new_status not in BOOKING_STATUS_TRANSITIONS.get(booking.status, set()):
            return jsonify({"error": f"Cannot move booking from {booking.status} to {new_status}"}), 409

        previous_status = booking.status
        booking.status = new_status
        booking.updated_at = datetime.now(timezone.utc)
        if new_status == "completed":
            booking.completed_at = booking.updated_at
            unit = db.get(AmbulanceUnit, booking.ambulance_id)
            if unit and unit.current_trip_id == booking.id:
                unit.is_available = True
                unit.current_trip_id = None
            tracking = db.query(AmbulanceTrackingSession).filter(
                AmbulanceTrackingSession.trip_id == booking.id
            ).first()
            if tracking:
                tracking.status = new_status
                tracking.tracking_active = False
                tracking.ended_at = booking.updated_at
        db.add(
            AmbulanceBookingEvent(
                id=f"bev-{uuid.uuid4().hex[:12]}",
                booking_id=booking.id,
                actor_user_id=g.current_user["id"],
                actor_role=g.current_user["role"],
                from_status=previous_status,
                to_status=new_status,
                note=(data.get("note") or "").strip()[:1000],
            )
        )
        db.flush()
        payload = _booking_payload(db, booking)
    log_audit(
        actor_user_id=g.current_user["id"],
        actor_role=g.current_user["role"],
        action="AMBULANCE_BOOKING_STATUS_UPDATED",
        resource_type="ambulance_bookings",
        resource_id=booking_id,
        metadata={"status": new_status},
    )
    _emit_booking_update(booking_id, payload)
    return jsonify({"booking": payload}), 200


@emergency_bp.post("/ambulance/bookings/<booking_id>/cancel")
@require_auth()
def cancel_ambulance_booking(booking_id: str):
    data = request.get_json(silent=True) or {}
    reason = (data.get("reason") or "").strip()
    if len(reason) < 3 or len(reason) > 500:
        return jsonify({"error": "Provide a cancellation reason between 3 and 500 characters"}), 422
    with get_db_session() as db:
        booking = db.get(AmbulanceBooking, booking_id)
        if not booking:
            return jsonify({"error": "Booking not found"}), 404
        role = g.current_user.get("role")
        is_patient_owner = role == ROLE_PATIENT and booking.patient_user_id == g.current_user["id"]
        driver = (
            _registered_driver(db, g.current_user["id"], require_verified=False)
            if is_ambulance_driver(g.current_user)
            else None
        )
        is_assigned_driver = bool(driver and booking.driver_id == driver.id)
        if not (is_patient_owner or is_assigned_driver):
            return jsonify({"error": "Only the patient or assigned driver can cancel this booking"}), 403
        if "cancelled" not in BOOKING_STATUS_TRANSITIONS.get(booking.status, set()):
            return jsonify({"error": "This booking can no longer be cancelled"}), 409

        previous_status = booking.status
        booking.status = "cancelled"
        booking.cancellation_reason = reason
        booking.updated_at = datetime.now(timezone.utc)
        if booking.ambulance_id:
            unit = db.get(AmbulanceUnit, booking.ambulance_id)
            if unit and unit.current_trip_id == booking.id:
                unit.is_available = True
                unit.current_trip_id = None
        tracking = db.query(AmbulanceTrackingSession).filter(
            AmbulanceTrackingSession.trip_id == booking.id
        ).first()
        if tracking:
            tracking.status = "cancelled"
            tracking.tracking_active = False
            tracking.ended_at = booking.updated_at
        db.add(
            AmbulanceBookingEvent(
                id=f"bev-{uuid.uuid4().hex[:12]}",
                booking_id=booking.id,
                actor_user_id=g.current_user["id"],
                actor_role=role,
                from_status=previous_status,
                to_status="cancelled",
                note=reason,
            )
        )
        db.flush()
        payload = _booking_payload(db, booking)
    _emit_booking_update(booking_id, payload)
    return jsonify({"booking": payload}), 200


@emergency_bp.put("/ambulance/bookings/<booking_id>/location")
@require_auth(roles={ROLE_AMBULANCE_DRIVER})
@rate_limit("ambulance_gps", 40, 60, key_func=_current_user_id, what="GPS updates")
def update_ambulance_booking_location(booking_id: str):
    """One real GPS fix from the assigned driver's device (sent every 3-5 s while sharing).

    Stored in SQL (latest position on the unit + a LocationUpdate row) and pushed only to the booking's
    private Socket.IO room (owner patient, assigned driver, destination hospital staff, super admins).
    """
    data = request.get_json(silent=True) or {}
    coords = _valid_gps_coords(data.get("lat"), data.get("lng"))
    if not coords:
        return jsonify({"error": "Valid lat (-90..90) and lng (-180..180) are required"}), 422
    speed_kmh, error = _optional_number(data, "speed_kmh", 0, 160)
    if error:
        return jsonify({"error": error}), 422
    accuracy_m, error = _optional_number(data, "accuracy_m", 0, 50000)
    if error:
        return jsonify({"error": error}), 422
    heading_in, error = _optional_number(data, "heading_deg", 0, 360)
    if error:
        return jsonify({"error": error}), 422
    now = datetime.now(timezone.utc)
    device_ts, error = tracking.parse_device_timestamp(data.get("recorded_at"), now)
    if error:
        return jsonify({"error": error}), 422

    with get_db_session() as db:
        driver, booking, failure = _assigned_active_booking(db, booking_id)
        if failure:
            return failure
        unit = db.get(AmbulanceUnit, booking.ambulance_id)
        if not unit or unit.driver_id != driver.id or unit.is_mock_data:
            return jsonify({"error": "Assigned genuine ambulance not found"}), 409

        lat, lng = coords
        previous = db.query(AmbulanceLocation).filter(AmbulanceLocation.ambulance_id == unit.id).first()
        if heading_in is not None:
            heading = int(round(heading_in)) % 360
        elif previous and (abs(previous.latitude - lat) > 1e-6 or abs(previous.longitude - lng) > 1e-6):
            heading = _bearing_deg(previous.latitude, previous.longitude, lat, lng)
        else:
            heading = previous.heading_deg if previous else 0
        stored_speed = speed_kmh if speed_kmh is not None else 0.0
        unit.current_lat = lat
        unit.current_lng = lng
        unit.last_gps_update = now
        unit.gps_source = "browser_gps"
        if previous:
            previous.latitude = lat
            previous.longitude = lng
            previous.speed_kmh = stored_speed
            previous.heading_deg = heading
            previous.gps_source = "browser_gps"
            previous.gps_label = tracking.REAL_GPS_LABEL
            previous.is_available = False
            previous.updated_at = now
        else:
            db.add(
                AmbulanceLocation(
                    id=f"aloc-{unit.id}",
                    ambulance_id=unit.id,
                    vehicle_number=unit.vehicle_number,
                    driver_user_id=g.current_user["id"],
                    latitude=lat,
                    longitude=lng,
                    speed_kmh=stored_speed,
                    heading_deg=heading,
                    gps_source="browser_gps",
                    gps_label=tracking.REAL_GPS_LABEL,
                    is_available=False,
                )
            )
        session = _tracking_session_for(db, booking, g.current_user["id"])
        fix_time = device_ts or now
        session.last_location_at = fix_time
        session.gps_status = "sharing"
        session.gps_status_at = now
        db.add(
            LocationUpdate(
                id=f"loc-{uuid.uuid4().hex[:12]}",
                session_id=session.id,
                ambulance_id=unit.id,
                latitude=lat,
                longitude=lng,
                speed_kmh=stored_speed,
                heading_deg=heading,
                gps_source="browser_gps",
                recorded_at=now,
                accuracy_m=accuracy_m,
                device_timestamp=device_ts,
                speed_reported=speed_kmh is not None,
            )
        )
        db.flush()
        payload = _booking_payload(db, booking)
        view = tracking.build_booking_tracking(db, booking, viewer="driver", include_route=False, now=now)
        location_payload = {
            "booking_id": booking.id,
            "lat": lat,
            "lng": lng,
            "accuracy_m": accuracy_m,
            "speed_kmh": speed_kmh,
            "heading_deg": heading,
            "gps_source": "browser_gps",
            "gps_label": tracking.REAL_GPS_LABEL,
            "recorded_at": fix_time.isoformat(),
            "updated_at": now.isoformat(),
            "tracking_state": view["tracking"]["state"],
            "state_label": view["tracking"]["state_label"],
        }
    from app import socketio

    socketio.emit("ambulance_booking_location", location_payload, to=f"ambulance_booking:{booking_id}")
    return jsonify({"booking": payload, "location": location_payload, "tracking": view["tracking"]}), 200


@emergency_bp.post("/ambulance/bookings/<booking_id>/gps-status")
@require_auth(roles={ROLE_AMBULANCE_DRIVER})
@rate_limit("ambulance_gps_status", 30, 60, key_func=_current_user_id, what="GPS status reports")
def report_booking_gps_status(booking_id: str):
    """The driver's device reports sharing / permission_denied / unavailable / stopped, so the patient
    sees "GPS permission required" instead of a silently frozen marker."""
    data = request.get_json(silent=True) or {}
    status = str(data.get("status") or "").strip().lower()
    if status not in tracking.GPS_STATUSES:
        return jsonify({"error": f"status must be one of {sorted(tracking.GPS_STATUSES)}"}), 422
    now = datetime.now(timezone.utc)
    with get_db_session() as db:
        _driver, booking, failure = _assigned_active_booking(db, booking_id)
        if failure:
            return failure
        session = _tracking_session_for(db, booking, g.current_user["id"])
        session.gps_status = status
        session.gps_status_at = now
        db.flush()
        view = tracking.build_booking_tracking(db, booking, viewer="driver", include_route=False, now=now)
    from app import socketio

    socketio.emit(
        "ambulance_tracking_update",
        {
            "booking_id": booking_id,
            "tracking_state": view["tracking"]["state"],
            "state_label": view["tracking"]["state_label"],
            "gps_status": status,
        },
        to=f"ambulance_booking:{booking_id}",
    )
    return jsonify({"tracking": view["tracking"]}), 200


@emergency_bp.get("/ambulance/bookings/<booking_id>/tracking")
@require_auth()
def get_booking_tracking(booking_id: str):
    with get_db_session() as db:
        booking = db.get(AmbulanceBooking, booking_id)
        if not booking:
            return jsonify({"error": "Booking not found"}), 404
        viewer = _booking_viewer(db, g.current_user, booking)
        if not viewer:
            return jsonify({"error": "You are not allowed to track this booking", "error_code": "FORBIDDEN_OWNERSHIP"}), 403
        return jsonify(tracking.build_booking_tracking(db, booking, viewer=viewer)), 200


@emergency_bp.post("/ambulance/bookings/<booking_id>/share")
@require_auth(roles={ROLE_PATIENT})
def share_booking_tracking(booking_id: str):
    """The patient chooses to share a read-only tracking link (e.g. with an emergency contact)."""
    with get_db_session() as db:
        booking = db.get(AmbulanceBooking, booking_id)
        if not booking:
            return jsonify({"error": "Booking not found"}), 404
        if booking.patient_user_id != g.current_user["id"]:
            return jsonify({"error": "Only the patient who booked can share tracking", "error_code": "FORBIDDEN_OWNERSHIP"}), 403
        if booking.status in tracking.ENDED_BOOKING_STATUSES:
            return jsonify({"error": "This booking has ended; there is nothing to track", "error_code": "TRACKING_ENDED"}), 409
    token = tracking.make_share_token("booking", booking_id)
    log_audit(
        actor_user_id=g.current_user["id"],
        actor_role=g.current_user["role"],
        action="TRACKING_LINK_SHARED",
        resource_type="ambulance_bookings",
        resource_id=booking_id,
    )
    return jsonify(
        {
            "token": token,
            "path": f"/track/booking/{token}",
            "expires_in_seconds": tracking.SHARE_MAX_AGE_SECONDS,
            "notice": "Anyone with this link can see the ambulance position and status until the trip ends "
            "or the link expires. It never shows the pickup address, pickup coordinates or phone numbers.",
        }
    ), 200


@emergency_bp.get("/ambulance/track/shared/<token>")
@rate_limit("shared_tracking", 60, 60, what="tracking refreshes")
def shared_booking_tracking(token: str):
    booking_id = tracking.read_share_token("booking", token)
    not_found = jsonify({"error": "This tracking link is invalid or has expired", "error_code": "SHARE_LINK_INVALID"}), 404
    if not booking_id:
        return not_found
    with get_db_session() as db:
        booking = db.get(AmbulanceBooking, booking_id)
        if not booking:
            return not_found
        return jsonify(tracking.build_booking_tracking(db, booking, viewer="shared")), 200


@emergency_bp.get("/ambulances/nearby")
def nearby_ambulances():
    lat = request.args.get("lat", type=float)
    lng = request.args.get("lng", type=float)
    radius_km = request.args.get("radius_km", default=25.0, type=float)
    include_mock = request.args.get("include_mock", "true").lower() != "false"
    verified_only = request.args.get("verified_only", "false").lower() == "true"
    available_only = request.args.get("available_only", "true").lower() == "true"

    if lat is not None and lng is not None and not _valid_gps_coords(lat, lng):
        return jsonify({"error": "Valid lat and lng required"}), 422

    caller = _signed_in_caller()
    ambs = _collect_unified_ambulances(
        include_mock=include_mock,
        verified_only=verified_only,
        reveal_contact=caller is not None,
        user_lat=lat,
        user_lng=lng,
        radius_km=radius_km if (lat is not None and lng is not None) else None,
    )
    if available_only:
        ambs = [a for a in ambs if a.get("is_available")]
    ambs = [_for_signed_in(caller, a) for a in ambs]
    return jsonify(
        {
            "ambulances": ambs,
            "total": len(ambs),
            "disclaimer": "Government 108 live ambulance feeds are NOT claimed here. Dial 108 / 112 in life-threatening emergencies.",
        }
    ), 200


@emergency_bp.get("/ambulance/available")
@require_auth()
def list_ambulances():
    ambs = _collect_unified_ambulances(include_mock=True, reveal_contact=True)
    return jsonify({"ambulances": [_for_signed_in(g.current_user, a) for a in ambs]}), 200


@emergency_bp.put("/ambulance/<ambulance_id>/location")
@require_auth(roles=FLEET_ROLES)
def update_ambulance_location(ambulance_id: str):
    if not can_operate_ambulance(g.current_user, ambulance_id):
        return jsonify({"error": "Only this ambulance's driver or its hospital administrator can update its location", "error_code": "FORBIDDEN_OWNERSHIP"}), 403
    data = request.get_json(silent=True) or {}
    coords = _valid_gps_coords(data.get("lat"), data.get("lng"))
    if not coords:
        return jsonify({"error": "Valid lat (-90..90) and lng (-180..180) are required"}), 422
    new_lat, new_lng = coords

    speed_in, error = _optional_number(data, "speed_kmh", 0, 160)
    heading_in, heading_error = _optional_number(data, "heading_deg", 0, 360)
    if error or heading_error:
        return jsonify({"error": error or heading_error}), 422
    gps_source = str(data.get("gps_source") or "browser_gps").strip().lower()
    if gps_source not in {"browser_gps", "real_android_gps", "simulated_demo"}:
        return jsonify({"error": "gps_source must be browser_gps, real_android_gps or simulated_demo"}), 422

    amb = firebase_gw.store.get_doc("ambulances", ambulance_id)
    with get_db_session() as db:
        sql_unit = db.get(AmbulanceUnit, ambulance_id)
        if not amb and not sql_unit:
            return jsonify({"error": "Ambulance not found"}), 404
        # Demo units only ever carry DEMO GPS; genuine units never carry simulated positions.
        demo_unit = bool(sql_unit.is_mock_data) if sql_unit else (amb or {}).get("data_classification") == DATA_SIMULATED
        if demo_unit:
            gps_source = "simulated_demo"
        elif gps_source == "simulated_demo":
            return jsonify({"error": "Simulated GPS is only accepted for demo ambulances", "error_code": "DEMO_GPS_NOT_ALLOWED"}), 422
        prev_lat = float((amb or {}).get("lat") or (sql_unit.current_lat if sql_unit and sql_unit.current_lat is not None else new_lat))
        prev_lng = float((amb or {}).get("lng") or (sql_unit.current_lng if sql_unit and sql_unit.current_lng is not None else new_lng))
        heading_deg = int(round(heading_in)) % 360 if heading_in is not None else _bearing_deg(prev_lat, prev_lng, new_lat, new_lng)
        # No invented speed: unknown speed is stored as 0 in SQL and shown as "not reported" (None).
        speed_kmh = float(speed_in) if speed_in is not None else 0.0
        gps_label = "REAL ANDROID GPS" if gps_source == "real_android_gps" else ("BROWSER LIVE GPS" if gps_source == "browser_gps" else "DEMO / SIMULATED")
        now_dt = datetime.now(timezone.utc)
        updated_at = utc_now_iso()

        if sql_unit:
            sql_unit.current_lat = new_lat
            sql_unit.current_lng = new_lng
            sql_unit.gps_source = gps_source
            sql_unit.last_gps_update = now_dt
        sql_loc = db.query(AmbulanceLocation).filter(AmbulanceLocation.ambulance_id == ambulance_id).first()
        if sql_loc:
            sql_loc.latitude = new_lat
            sql_loc.longitude = new_lng
            sql_loc.speed_kmh = speed_kmh
            sql_loc.heading_deg = heading_deg
            sql_loc.gps_source = gps_source
            sql_loc.gps_label = gps_label
        elif sql_unit:
            db.add(
                AmbulanceLocation(
                    id=f"aloc-{uuid.uuid4().hex[:8]}",
                    ambulance_id=ambulance_id,
                    vehicle_number=sql_unit.vehicle_number,
                    driver_user_id=g.current_user["id"],
                    latitude=new_lat,
                    longitude=new_lng,
                    speed_kmh=speed_kmh,
                    heading_deg=heading_deg,
                    gps_source=gps_source,
                    gps_label=gps_label,
                    is_available=sql_unit.is_available,
                )
            )
        trip_id_ref = (amb or {}).get("current_trip_id") or (sql_unit.current_trip_id if sql_unit else None)

    updated = firebase_gw.store.set_doc(
        "ambulances",
        ambulance_id,
        {
            "id": ambulance_id,
            "lat": new_lat,
            "lng": new_lng,
            "speed_kmh": speed_in,
            "heading_deg": heading_deg,
            "gps_source": gps_source,
            "gps_label": gps_label,
            "last_location_update": updated_at,
            "data_classification": DATA_LIVE if gps_source in {"real_android_gps", "browser_gps"} else DATA_SIMULATED,
        },
        merge=True,
    )
    firebase_gw.store.rtdb_set(
        f"ambulance_locations/{ambulance_id}",
        {
            "lat": new_lat,
            "lng": new_lng,
            "speed_kmh": speed_kmh,
            "heading_deg": heading_deg,
            "gps_source": gps_source,
            "gps_label": gps_label,
            "updated_at": updated_at,
        },
    )

    trip_id = trip_id_ref
    if trip_id:
        trip = firebase_gw.store.get_doc("trips", trip_id)
        if trip and trip.get("status") not in {"completed", "cancelled"}:
            if trip.get("status") in {"patient_picked_up", "en_route_to_hospital"} and trip.get("hospital_lat") is not None:
                target_lat, target_lng = float(trip["hospital_lat"]), float(trip["hospital_lng"])
            else:
                target_lat = float(trip.get("patient_lat") or new_lat)
                target_lng = float(trip.get("patient_lng") or new_lng)
            dist_km, eta_mins = _road_distance_and_eta(new_lat, new_lng, target_lat, target_lng)
            updated_trip = firebase_gw.store.set_doc(
                "trips",
                trip_id,
                {
                    "ambulance_lat": new_lat,
                    "ambulance_lng": new_lng,
                    "speed_kmh": speed_kmh,
                    "heading_deg": heading_deg,
                    "road_distance_km": dist_km,
                    "eta_minutes": eta_mins,
                    "gps_label": gps_label,
                    "last_location_update": updated_at,
                },
                merge=True,
            )
            firebase_gw.store.add_doc(
                "tracking_history",
                {"trip_id": trip_id, "ambulance_id": ambulance_id, "lat": new_lat, "lng": new_lng, "gps_source": gps_source},
            )
            _emit_location_and_status(updated_trip, ambulance_id, new_lat, new_lng, speed_kmh, heading_deg, gps_source, gps_label, updated_at)
    return jsonify({"ambulance": updated}), 200


@emergency_bp.post("/emergency/request")
@require_auth(roles={ROLE_PATIENT})
def create_emergency_request():
    data = request.get_json(silent=True) or {}
    coords = _valid_gps_coords(data.get("lat"), data.get("lng"))
    if not coords:
        return jsonify({"error": "Actual pickup lat and lng coordinates are required"}), 422
    lat, lng = coords
    requested_ambulance_id = (data.get("ambulance_id") or "").strip() or None
    category = data.get("category", "medical_emergency")
    severity = data.get("severity", "critical")
    patient_notes = (data.get("notes") or "").strip()

    req_id = f"emg-{uuid.uuid4().hex[:10]}"
    # This legacy SOS is a DEMO simulation: it uses only simulated demo hospitals and demo ambulances,
    # so no genuine hospital receives a demo dispatch and no genuine unit is moved by simulated GPS.
    hospitals = [
        h
        for h in firebase_gw.store.query("hospitals", [("emergency_services", "==", True)])
        if is_simulated_document(h)
    ]
    matched_hosp = None
    best_hosp_eta = None
    for h in hospitals:
        if h.get("lat") is not None and h.get("lng") is not None:
            dist, eta = _road_distance_and_eta(lat, lng, h["lat"], h["lng"])
            if matched_hosp is None or eta < best_hosp_eta:
                matched_hosp = {**h, "road_distance_km": dist, "road_eta_minutes": eta, "is_simulated": True}
                best_hosp_eta = eta
    with get_db_session() as db:
        sql_unit_flags = {row.id: bool(row.is_mock_data) for row in db.query(AmbulanceUnit.id, AmbulanceUnit.is_mock_data).all()}

    def is_demo_unit(doc: dict) -> bool:
        if doc.get("id") in sql_unit_flags:
            return sql_unit_flags[doc["id"]]
        return doc.get("data_classification") == DATA_SIMULATED

    firebase_gw.store.set_doc(
        "emergency_requests",
        req_id,
        {
            "id": req_id,
            "patient_user_id": g.current_user["id"],
            "patient_name": g.current_user["full_name"],
            "category": category,
            "severity": severity,
            "notes": patient_notes,
            "lat": lat,
            "lng": lng,
            "matched_hospital_id": matched_hosp["id"] if matched_hosp else None,
            "matched_hospital_name": matched_hosp["name"] if matched_hosp else None,
            "status": "requested",
        },
    )

    # Automatic or requested atomic ambulance assignment
    def assign_txn(store):
        ambs = [a for a in store.query("ambulances", [("is_available", "==", True)]) if is_demo_unit(a)]
        chosen_entry = None
        if requested_ambulance_id:
            for a in ambs:
                if a["id"] == requested_ambulance_id and a.get("lat") is not None and a.get("lng") is not None:
                    d_km, e_m = _road_distance_and_eta(lat, lng, a["lat"], a["lng"])
                    chosen_entry = (e_m, d_km, a)
                    break
        if chosen_entry is None:
            candidates = []
            for a in ambs:
                if a.get("lat") is not None and a.get("lng") is not None:
                    dist, eta = _road_distance_and_eta(lat, lng, a["lat"], a["lng"])
                    candidates.append((eta, dist, a))
            if not candidates:
                return None
            candidates.sort(key=lambda x: x[0])
            chosen_entry = candidates[0]
        eta, dist, chosen = chosen_entry
        trip_id = f"trip-{uuid.uuid4().hex[:10]}"

        amb_lat = float(chosen["lat"])
        amb_lng = float(chosen["lng"])
        # No invented destination: without a demo hospital that has coordinates the demo ends at pickup.
        hosp_lat = float(matched_hosp["lat"]) if matched_hosp else None
        hosp_lng = float(matched_hosp["lng"]) if matched_hosp else None

        route_to_patient = _build_route_waypoints(amb_lat, amb_lng, lat, lng, steps=14)
        route_to_hospital = _build_route_waypoints(lat, lng, hosp_lat, hosp_lng, steps=14) if matched_hosp else []
        heading = _bearing_deg(amb_lat, amb_lng, lat, lng)
        now_iso = utc_now_iso()

        store.set_doc("ambulances", chosen["id"], {"is_available": False, "current_trip_id": trip_id, "heading_deg": heading}, merge=True)
        store.set_doc("emergency_requests", req_id, {"status": "assigned", "trip_id": trip_id, "ambulance_id": chosen["id"]}, merge=True)
        trip = store.set_doc(
            "trips",
            trip_id,
            {
                "id": trip_id,
                "emergency_request_id": req_id,
                "patient_user_id": g.current_user["id"],
                "patient_name": g.current_user["full_name"],
                "category": category,
                "severity": severity,
                "notes": patient_notes,
                "ambulance_id": chosen["id"],
                "vehicle_number": chosen["vehicle_number"],
                "ambulance_type": chosen.get("ambulance_type", "ALS (Advanced Life Support)"),
                "driver_name": chosen["driver_name"],
                "paramedic_name": chosen.get("paramedic_name", "Paramedic Crew"),
                "equipment": chosen.get("equipment", ["AED", "Oxygen", "Monitor"]),
                "hospital_id": matched_hosp["id"] if matched_hosp else None,
                "hospital_name": matched_hosp["name"] if matched_hosp else None,
                "patient_lat": lat,
                "patient_lng": lng,
                "ambulance_lat": amb_lat,
                "ambulance_lng": amb_lng,
                "hospital_lat": hosp_lat,
                "hospital_lng": hosp_lng,
                "speed_kmh": 0,
                "heading_deg": heading,
                "route_to_patient": route_to_patient,
                "route_to_hospital": route_to_hospital,
                "sim_step": 0,
                "simulation_running": False,
                "road_distance_km": dist,
                "eta_minutes": eta,
                "gps_label": "DEMO / SIMULATED",
                "gps_source": "simulated_demo",
                "tracking_mode": "DEMO_TRACKING",
                "data_classification": DATA_SIMULATED,
                "hospital_is_simulated": bool(matched_hosp),
                "demo_only": True,
                "dispatch_confirmed": False,
                "status": "assigned",
                "tracking_active": True,
                "timeline": [
                    {"status": "requested", "label": STATUS_LABELS["requested"], "note": f"Category: {category}", "timestamp": now_iso},
                    {"status": "assigned", "label": "DEMO unit selected — no driver acceptance recorded", "note": f"Demonstration session only for {chosen['vehicle_number']}; not an operational dispatch.", "timestamp": now_iso},
                ],
                "last_location_update": now_iso,
            },
        )
        return trip

    trip = firebase_gw.store.run_atomic(assign_txn)
    if trip:
        with get_db_session() as db:
            sql_u = db.get(AmbulanceUnit, trip["ambulance_id"])
            if sql_u:
                sql_u.is_available = False
                sql_u.current_trip_id = trip["id"]
                sql_u.destination_hospital_name = trip.get("hospital_name") or ""
    log_audit(actor_user_id=g.current_user["id"], actor_role=ROLE_PATIENT, action="EMERGENCY_SOS_CREATED", resource_type="emergency_requests", resource_id=req_id)

    if trip:
        from app import socketio

        # A signal without patient details: the screens then load the trip with their own sign-in.
        signal = {k: trip.get(k) for k in ("id", "vehicle_number", "category", "status", "hospital_id", "hospital_name", "eta_minutes", "demo_only")}
        for room in _dispatch_rooms_for_trip(trip):
            socketio.emit("new_emergency_dispatch", {"trip": signal}, to=room)

    return jsonify(
        {
            "emergency_request": firebase_gw.store.get_doc("emergency_requests", req_id),
            "matched_hospital": matched_hosp,
            "trip": trip,
            "dispatch_confirmed": False,
            "disclaimer": "Legacy SOS demonstration only; no operational dispatch or driver acceptance is confirmed. This is a college project prototype, not an operational emergency dispatch service. For real emergencies in India, call 112.",
        }
    ), 201


@emergency_bp.get("/emergency/requests")
@require_auth()
def list_emergency_requests():
    """Patients see their own; hospital admins/staff see emergencies routed to their hospital;
    drivers see trips of their own ambulance; super admins see all. Nobody else sees any."""
    user = g.current_user
    store = firebase_gw.store
    if is_super_admin(user):
        reqs = store.query("emergency_requests")
        trips = store.query("trips")
    else:
        req_map = {r["id"]: r for r in store.query("emergency_requests", [("patient_user_id", "==", user["id"])])}
        trip_map = {t["id"]: t for t in store.query("trips", [("patient_user_id", "==", user["id"])])}
        hospital_ids = sorted(trip_hospital_ids(user))
        if hospital_ids:
            req_map.update({r["id"]: r for r in store.query("emergency_requests", [("matched_hospital_id", "in", hospital_ids)])})
            trip_map.update({t["id"]: t for t in store.query("trips", [("hospital_id", "in", hospital_ids)])})
        if is_ambulance_driver(user):
            own_ambulances = [a["id"] for a in store.query("ambulances", [("driver_user_id", "==", user["id"])])]
            if own_ambulances:
                trip_map.update({t["id"]: t for t in store.query("trips", [("ambulance_id", "in", own_ambulances)])})
        reqs, trips = list(req_map.values()), list(trip_map.values())
    trips.sort(key=lambda t: t.get("last_location_update") or t.get("created_at") or "", reverse=True)
    return jsonify({"requests": [for_viewer(user, r) for r in reqs], "trips": [for_viewer(user, t) for t in trips]}), 200


@emergency_bp.get("/emergency/trip/<trip_id>")
@require_auth()
def get_trip_details(trip_id: str):
    trip = firebase_gw.store.get_doc("trips", trip_id)
    if not trip:
        return jsonify({"error": "Trip not found"}), 404
    if not can_view_trip(g.current_user, trip):
        return jsonify({"error": "Unauthorized", "error_code": "FORBIDDEN_OWNERSHIP"}), 403
    amb = firebase_gw.store.get_doc("ambulances", trip.get("ambulance_id") or "")
    hosp = firebase_gw.store.get_doc("hospitals", trip.get("hospital_id") or "")
    history = firebase_gw.store.query("tracking_history", [("trip_id", "==", trip_id)])

    # Compute connectivity freshness
    conn_status = "LIVE"
    seconds_since = 0
    last_upd = trip.get("last_location_update")
    if last_upd:
        try:
            dt = datetime.fromisoformat(str(last_upd).replace("Z", "+00:00"))
            seconds_since = max(0, int((datetime.now(timezone.utc) - dt).total_seconds()))
            if seconds_since > 60:
                conn_status = "CONNECTION_LOST"
            elif seconds_since > 20:
                conn_status = "SIGNAL_DELAYED"
        except Exception:
            pass

    trip = for_viewer(g.current_user, trip)
    return jsonify(
        {
            "trip": {**trip, "connectivity_status": conn_status, "seconds_since_last_update": seconds_since},
            "ambulance": amb,
            "hospital": hosp,
            "tracking_history": [] if trip.get("patient_details_hidden") else history[-30:],
        }
    ), 200


def _can_open_trip_link(trip: dict, share_token: str, bearer: str) -> bool:
    """A trip's tracking view: with the patient's signed share link, or as a signed-in viewer who may
    see the trip (owner, its hospital, its driver, super admin). The trip ID alone is not enough."""
    if share_token and tracking.read_share_token("trip", share_token) == trip.get("id"):
        return True
    user = _resolve_socket_user(bearer) if bearer else None
    return bool(user and can_view_trip(user, trip))


@emergency_bp.post("/emergency/trip/<trip_id>/share")
@require_auth()
def share_trip_tracking(trip_id: str):
    trip = firebase_gw.store.get_doc("trips", trip_id)
    if not trip:
        return jsonify({"error": "Trip not found"}), 404
    if trip.get("patient_user_id") != g.current_user["id"] and not is_super_admin(g.current_user):
        return jsonify({"error": "Only the patient who started this session can share it", "error_code": "FORBIDDEN_OWNERSHIP"}), 403
    token = tracking.make_share_token("trip", trip_id)
    return jsonify(
        {
            "token": token,
            "path": f"/track/{trip_id}?share={token}",
            "expires_in_seconds": tracking.SHARE_MAX_AGE_SECONDS,
            "notice": "DEMO tracking link. It shows the simulated ambulance and status only, never your notes or name.",
        }
    ), 200


@emergency_bp.get("/emergency/track/<trip_id>")
@rate_limit("shared_trip_tracking", 60, 60, what="tracking refreshes")
def public_track_trip(trip_id: str):
    """Shareable DEMO tracking view: needs the patient's signed share link or an allowed signed-in viewer."""
    trip = firebase_gw.store.get_doc("trips", trip_id)
    header = request.headers.get("Authorization", "")
    bearer = header[7:].strip() if header.startswith("Bearer ") else ""
    if not trip or not _can_open_trip_link(trip, request.args.get("share", ""), bearer):
        return jsonify({"error": "Live tracking session not found, or the link has expired", "error_code": "SHARE_LINK_INVALID"}), 404
    if bearer and tracking.read_share_token("trip", request.args.get("share", "")) != trip_id:
        trip = for_viewer(_resolve_socket_user(bearer), trip)

    conn_status = "LIVE"
    seconds_since = 0
    last_upd = trip.get("last_location_update")
    if last_upd:
        try:
            dt = datetime.fromisoformat(str(last_upd).replace("Z", "+00:00"))
            seconds_since = max(0, int((datetime.now(timezone.utc) - dt).total_seconds()))
            if seconds_since > 60:
                conn_status = "CONNECTION_LOST"
            elif seconds_since > 20:
                conn_status = "SIGNAL_DELAYED"
        except Exception:
            pass

    safe_trip = {
        "id": trip["id"],
        "status": trip.get("status"),
        "demo_only": trip.get("demo_only", True),
        "dispatch_confirmed": trip.get("dispatch_confirmed", False),
        "category": trip.get("category"),
        "vehicle_number": trip.get("vehicle_number"),
        "ambulance_type": trip.get("ambulance_type"),
        "driver_name": trip.get("driver_name"),
        "paramedic_name": trip.get("paramedic_name"),
        "equipment": trip.get("equipment", []),
        "hospital_id": trip.get("hospital_id"),
        "hospital_name": trip.get("hospital_name"),
        "patient_location_protected": True,
        "ambulance_lat": trip.get("ambulance_lat"),
        "ambulance_lng": trip.get("ambulance_lng"),
        "hospital_lat": trip.get("hospital_lat"),
        "hospital_lng": trip.get("hospital_lng"),
        "speed_kmh": trip.get("speed_kmh", 0),
        "heading_deg": trip.get("heading_deg", 0),
        "route_to_hospital": trip.get("route_to_hospital", []),
        "road_distance_km": trip.get("road_distance_km"),
        "eta_minutes": trip.get("eta_minutes"),
        "gps_label": trip.get("gps_label", "DEMO / SIMULATED"),
        "gps_source": trip.get("gps_source", "simulated_demo"),
        "tracking_mode": "DEMO_TRACKING" if trip.get("demo_only", True) else "REAL_GPS",
        "hospital_is_simulated": trip.get("hospital_is_simulated", bool(trip.get("demo_only", True))),
        "tracking_active": trip.get("tracking_active", True),
        "simulation_running": trip.get("simulation_running", False),
        "connectivity_status": conn_status,
        "seconds_since_last_update": seconds_since,
        "timeline": trip.get("timeline", []),
        "last_location_update": trip.get("last_location_update"),
    }
    return jsonify({"trip": safe_trip}), 200


@emergency_bp.post("/emergency/trip/<trip_id>/simulate")
@require_auth()
def simulate_trip_gps(trip_id: str):
    trip = firebase_gw.store.get_doc("trips", trip_id)
    if not trip:
        return jsonify({"error": "Trip not found"}), 404
    if not can_run_trip_simulation(g.current_user, trip):
        return jsonify({"error": "Unauthorized", "error_code": "FORBIDDEN_OWNERSHIP"}), 403
    if not trip.get("demo_only", True):
        # Simulated movement is for DEMO sessions only and is never mixed into real GPS tracking.
        return jsonify({"error": "Simulation is only available for DEMO tracking sessions", "error_code": "DEMO_ONLY"}), 409

    data = request.get_json(silent=True) or {}
    mode = data.get("mode", "step")

    if mode == "stop":
        _stop_sim_thread(trip_id)
        updated = firebase_gw.store.set_doc("trips", trip_id, {"simulation_running": False}, merge=True)
        return jsonify({"trip": for_viewer(g.current_user, updated), "simulation_running": False}), 200

    if mode == "step":
        updated = _advance_trip_simulation_step(trip_id)
        return jsonify({"trip": for_viewer(g.current_user, updated)}), 200

    if mode == "start":
        if trip.get("status") in {"completed", "cancelled"}:
            return jsonify({"error": "Trip already finished"}), 400
        _stop_sim_thread(trip_id)
        stop_ev = threading.Event()
        with _SIM_LOCK:
            _SIM_THREADS[trip_id] = stop_ev
        firebase_gw.store.set_doc("trips", trip_id, {"simulation_running": True}, merge=True)

        def runner():
            while not stop_ev.is_set():
                cur = _advance_trip_simulation_step(trip_id)
                if not cur or cur.get("status") in {"completed", "cancelled"}:
                    break
                stop_ev.wait(1.15)
            with _SIM_LOCK:
                _SIM_THREADS.pop(trip_id, None)

        threading.Thread(target=runner, daemon=True).start()
        return jsonify({"trip": for_viewer(g.current_user, firebase_gw.store.get_doc("trips", trip_id)), "simulation_running": True}), 200

    return jsonify({"error": "Invalid simulation mode"}), 422


@emergency_bp.patch("/trip/<trip_id>/status")
@require_auth(roles=FLEET_ROLES)
def update_trip_status(trip_id: str):
    trip = firebase_gw.store.get_doc("trips", trip_id)
    if not trip:
        return jsonify({"error": "Trip not found"}), 404
    if not can_control_trip(g.current_user, trip):
        return jsonify(
            {"error": "Only the assigned driver or the destination hospital can change this trip", "error_code": "FORBIDDEN_OWNERSHIP"}
        ), 403
    data = request.get_json(silent=True) or {}
    new_status = data.get("status")
    if new_status not in VALID_TRIP_STATUSES:
        return jsonify({"error": f"Invalid trip status. Allowed: {sorted(VALID_TRIP_STATUSES)}"}), 422

    timeline = _append_timeline(trip, new_status, data.get("note"))
    updates = {"status": new_status, "timeline": timeline}
    eta_minutes, error = _optional_number(data, "eta_minutes", 0, 1440)
    if error:
        return jsonify({"error": error}), 422
    if eta_minutes is not None:
        updates["eta_minutes"] = int(eta_minutes)

    if new_status in {"completed", "cancelled"}:
        _stop_sim_thread(trip_id)
        updates["tracking_active"] = False
        updates["simulation_running"] = False
        firebase_gw.store.set_doc("ambulances", trip["ambulance_id"], {"is_available": True, "current_trip_id": None, "speed_kmh": 0}, merge=True)
        _release_unit(trip["ambulance_id"])

    updated = firebase_gw.store.set_doc("trips", trip_id, updates, merge=True)
    firebase_gw.store.set_doc("emergency_requests", trip["emergency_request_id"], {"status": new_status}, merge=True)
    _emit_trip_status(updated)
    return jsonify({"trip": for_viewer(g.current_user, updated)}), 200


@emergency_bp.get("/ambulance/drivers")
@require_auth(roles=FLEET_ROLES)
def list_ambulance_drivers():
    """Drivers' phones and licence numbers: super admin sees all, a hospital admin their hospital's
    drivers, a driver only their own profile."""
    user = g.current_user
    with get_db_session() as db:
        query = db.query(AmbulanceDriver)
        if not is_super_admin(user):
            hospital_ids = managed_hospital_ids(user)
            condition = AmbulanceDriver.user_id == user["id"]
            if hospital_ids:
                condition = condition | AmbulanceDriver.hospital_id.in_(hospital_ids)
            query = query.filter(condition)
        rows = query.order_by(AmbulanceDriver.created_at.desc()).all()
        return jsonify(
            {
                "drivers": [
                    {
                        "id": d.id,
                        "user_id": d.user_id,
                        "hospital_id": d.hospital_id,
                        "full_name": d.full_name,
                        "phone": d.phone,
                        "license_number": d.license_number,
                        "verification_status": d.verification_status,
                        "is_verified": d.is_verified,
                        "is_active": d.is_active,
                    }
                    for d in rows
                ]
            }
        ), 200


@emergency_bp.post("/ambulance/drivers/register")
@require_auth(roles=FLEET_ROLES)
def register_ambulance_driver():
    data = request.get_json(silent=True) or {}
    user = g.current_user
    registering_self = is_ambulance_driver(user)
    if not registering_self and not (is_super_admin(user) or has_role(user, ROLE_HOSPITAL_ADMIN)):
        return jsonify({"error": "Only ambulance drivers (for themselves) or hospital administrators can register driver profiles"}), 403
    full_name = (data.get("full_name") or user.get("full_name") or "").strip()
    license_number = (data.get("license_number") or "").strip().upper()
    if len(full_name) < 2 or not license_number:
        return jsonify({"error": "full_name and license_number are required"}), 422

    with get_db_session() as db:
        if db.query(AmbulanceDriver).filter(AmbulanceDriver.license_number == license_number).first():
            return jsonify({"error": "Driver with this license number already registered"}), 409
        if registering_self:
            requested_hospital_id = user.get("hospital_id")  # a driver joins their own hospital only
        else:
            requested_hospital_id = str(data.get("hospital_id") or user.get("hospital_id") or "").strip() or None
        hospital_id = resolve_sql_hospital_id(db, requested_hospital_id)
        if not registering_self and not hospital_id and requested_hospital_id in managed_hospital_ids(user):
            return jsonify({"error": "Complete your hospital profile first, then add drivers.", "error_code": "HOSPITAL_PROFILE_MISSING"}), 409
        if not registering_self and not is_super_admin(user) and (not hospital_id or hospital_id not in managed_hospital_ids(user)):
            return jsonify({"error": "Hospital administrators can only register drivers for their own hospital", "error_code": "FORBIDDEN_OWNERSHIP"}), 403
        linked_user_id = user["id"] if registering_self else (str(data.get("user_id") or "").strip() or None)
        if linked_user_id and not registering_self:
            # Only link a driver account, and only one that is not attached to a different hospital.
            linked_user = get_user(linked_user_id)
            if not linked_user or not is_ambulance_driver(linked_user):
                return jsonify({"error": "user_id must belong to a registered ambulance driver account"}), 422
            if linked_user.get("hospital_id") and resolve_sql_hospital_id(db, linked_user["hospital_id"]) != hospital_id:
                return jsonify({"error": "This driver account belongs to a different hospital", "error_code": "FORBIDDEN_OWNERSHIP"}), 403
        did = f"drv-{uuid.uuid4().hex[:10]}"
        drv = AmbulanceDriver(
            id=did,
            user_id=linked_user_id,
            hospital_id=hospital_id,
            full_name=full_name,
            phone=data.get("phone", g.current_user.get("phone") or ""),
            license_number=license_number,
            verification_status="pending_verification",
            is_verified=False,
        )
        db.add(drv)
    notify_admins("verification", "New ambulance driver to verify", "A driver sent a licence and waits for verification.", resource_id=did)
    log_audit(actor_user_id=g.current_user["id"], actor_role=g.current_user["role"], action="DRIVER_REGISTERED", resource_type="ambulance_drivers", resource_id=did)
    return jsonify({"driver": {"id": did, "full_name": full_name, "license_number": license_number, "verification_status": "pending_verification", "is_verified": False}}), 201


@emergency_bp.patch("/ambulance/drivers/<driver_id>/verify")
@require_auth(roles={ROLE_HOSPITAL_ADMIN, ROLE_SUPER_ADMIN})
def verify_ambulance_driver(driver_id: str):
    data = request.get_json(silent=True) or {}
    decision = data.get("decision", "verified")
    if decision not in {"verified", "rejected"}:
        return jsonify({"error": "decision must be verified or rejected"}), 422
    with get_db_session() as db:
        drv = db.get(AmbulanceDriver, driver_id)
        if not drv:
            return jsonify({"error": "Driver not found"}), 404
        if not is_super_admin(g.current_user) and drv.hospital_id not in managed_hospital_ids(g.current_user):
            return jsonify({"error": "You can only verify drivers of your own hospital", "error_code": "FORBIDDEN_OWNERSHIP"}), 403
        driver_hospital = db.get(Hospital, drv.hospital_id) if drv.hospital_id else None
        if (
            drv.verification_status == SIMULATED_STATUS
            or (drv.license_number or "").upper().startswith("DEMO-")
            or (driver_hospital is not None and driver_hospital.is_mock_data)
        ):
            # A driver of a simulated demo hospital is demo data and is never shown as verified.
            return jsonify(SIMULATED_VERIFICATION_ERROR), 409
        drv.verification_status = decision
        drv.is_verified = decision == "verified"
    log_audit(actor_user_id=g.current_user["id"], actor_role=g.current_user["role"], action="DRIVER_VERIFIED", resource_type="ambulance_drivers", resource_id=driver_id)
    return jsonify({"driver_id": driver_id, "verification_status": decision, "is_verified": decision == "verified"}), 200


@emergency_bp.get("/ambulance/operators")
def list_confirmed_ambulance_operators():
    """Real ambulance operators found in public sources, for people to call directly.

    These are phone numbers and websites, not vehicles: no listed operator shares its vehicles or GPS
    with SMARTCARE, so neither is shown. Distance is to the hospital that runs the service.
    """
    lat, lng = request.args.get("lat"), request.args.get("lng")
    coords = _valid_gps_coords(lat, lng) if lat is not None or lng is not None else None
    if (lat is not None or lng is not None) and not coords:
        return jsonify({"error": "Provide both valid lat and lng, or neither"}), 422
    with get_db_session() as db:
        rows = db.query(AmbulanceProvider).filter(AmbulanceProvider.listing_source.is_not(None), AmbulanceProvider.is_mock_data.is_(False)).all()
        hospital_ids = {p.hospital_id for p in rows if p.hospital_id}
        hospitals = {h.id: h for h in db.query(Hospital).filter(Hospital.id.in_(hospital_ids))} if hospital_ids else {}
        operators = []
        for p in rows:
            h = hospitals.get(p.hospital_id)
            base = (p.latitude, p.longitude) if p.latitude is not None and p.longitude is not None else ((h.latitude, h.longitude) if h is not None else None)
            distance = haversine_km(coords[0], coords[1], base[0], base[1]) if coords and base and base[0] is not None else None
            operators.append(
                {
                    "id": p.id,
                    "name": p.organization_name,
                    "provider_type": p.provider_type,
                    "phone": p.contact_phone or None,
                    "hospital_phone": (h.phone or None) if h is not None and not p.contact_phone else None,
                    "phone_note": p.phone_note,
                    "available_24x7": p.available_24x7,
                    "service_area": p.service_area,
                    "website": p.website,
                    "hospital_id": h.id if h is not None else None,
                    "hospital_name": h.name if h is not None else None,
                    "distance_km": distance,
                    "evidence": p.evidence,
                    "source_url": p.source_url,
                    "checked_at": p.checked_at.date().isoformat() if p.checked_at else None,
                    "is_verified": bool(p.is_verified),
                    "vehicles": None,
                    "live_gps": None,
                }
            )
    operators.sort(key=lambda o: (o["provider_type"] != "government_ems", o["distance_km"] is None, o["distance_km"] or 0, o["name"]))
    return jsonify(
        {
            "operators": operators,
            "notice": (
                "In an emergency call 108 or 112 first. These services are listed from public sources; SMARTCARE cannot "
                "dispatch them and does not know where their vehicles are."
            ),
        }
    ), 200


@emergency_bp.get("/ambulance/providers")
def list_ambulance_providers():
    with get_db_session() as db:
        rows = db.query(AmbulanceProvider).order_by(AmbulanceProvider.created_at.desc()).all()
        return jsonify(
            {
                "providers": [
                    {
                        "id": p.id,
                        "organization_name": p.organization_name,
                        "provider_type": p.provider_type,
                        "registration_number": p.registration_number,
                        # A listed operator's number is already public; a registered person's is not.
                        "contact_phone": _mask_phone(p.contact_phone, reveal=bool(p.listing_source)),
                        "city": p.city,
                        "state": p.state,
                        "verification_status": p.verification_status,
                        "is_verified": p.is_verified,
                        "is_mock_data": p.is_mock_data,
                        "is_public_listing": bool(p.listing_source),
                    }
                    for p in rows
                ]
            }
        ), 200


@emergency_bp.post("/ambulance/providers/register")
@require_auth(roles=FLEET_ROLES)
def register_ambulance_provider():
    data = request.get_json(silent=True) or {}
    org_name = (data.get("organization_name") or "").strip()
    reg_num = (data.get("registration_number") or "").strip()
    if len(org_name) < 3:
        return jsonify({"error": "organization_name (min 3 characters) is required"}), 422

    pid = f"prov-{uuid.uuid4().hex[:10]}"
    with get_db_session() as db:
        prov = AmbulanceProvider(
            id=pid,
            owner_user_id=g.current_user["id"],
            organization_name=org_name,
            provider_type=(data.get("provider_type") or "private_ems").strip(),
            registration_number=reg_num,
            contact_phone=(data.get("contact_phone") or g.current_user.get("phone") or "").strip(),
            city=(data.get("city") or "").strip(),
            state=(data.get("state") or "").strip(),
            verification_status="pending_verification",
            is_verified=False,
            is_mock_data=False,
        )
        db.add(prov)
    log_audit(actor_user_id=g.current_user["id"], actor_role=g.current_user["role"], action="PROVIDER_REGISTERED", resource_type="ambulance_providers", resource_id=pid)
    return jsonify(
        {
            "provider": {
                "id": pid,
                "organization_name": org_name,
                "registration_number": reg_num,
                "verification_status": "pending_verification",
                "is_verified": False,
            }
        }
    ), 201


@emergency_bp.patch("/ambulance/providers/<provider_id>/verify")
@require_auth(roles={ROLE_SUPER_ADMIN})
def verify_ambulance_provider(provider_id: str):
    # Providers are not tied to one hospital, so verifying them (which also verifies all their
    # units) is a platform decision: super admin only (was: any hospital administrator).
    data = request.get_json(silent=True) or {}
    decision = data.get("decision", "verified")
    if decision not in {"verified", "rejected"}:
        return jsonify({"error": "decision must be verified or rejected"}), 422
    with get_db_session() as db:
        prov = db.get(AmbulanceProvider, provider_id)
        if not prov:
            return jsonify({"error": "Provider not found"}), 404
        if prov.is_mock_data or prov.verification_status == SIMULATED_STATUS:
            return jsonify(SIMULATED_VERIFICATION_ERROR), 409
        if prov.listing_source:
            # Found in public sources; the operator itself never asked to take part or handed in papers.
            return jsonify(
                {
                    "error": "This ambulance service is only listed from public sources. It can be verified after it registers in SMARTCARE itself.",
                    "error_code": "LISTED_ONLY",
                }
            ), 409
        prov.verification_status = decision
        prov.is_verified = decision == "verified"
        for unit in db.query(AmbulanceUnit).filter(AmbulanceUnit.provider_id == provider_id).all():
            unit.verification_status = decision
            unit.is_verified = decision == "verified"
    log_audit(actor_user_id=g.current_user["id"], actor_role=g.current_user["role"], action="PROVIDER_VERIFIED", resource_type="ambulance_providers", resource_id=provider_id)
    return jsonify({"provider_id": provider_id, "verification_status": decision, "is_verified": decision == "verified"}), 200


@emergency_bp.post("/ambulance/register")
@require_auth(roles=FLEET_ROLES)
def register_ambulance_unit():
    data = request.get_json(silent=True) or {}
    vehicle_number = (data.get("vehicle_number") or "").strip().upper()
    if not vehicle_number:
        return jsonify({"error": "vehicle_number is required"}), 422

    coords = None
    if data.get("lat") is not None and data.get("lng") is not None:
        coords = _valid_gps_coords(data.get("lat"), data.get("lng"))
        if not coords:
            return jsonify({"error": "Invalid lat/lng coordinates"}), 422

    lat = coords[0] if coords else None
    lng = coords[1] if coords else None
    amb_id = f"amb-{uuid.uuid4().hex[:8]}"
    amb_type = (data.get("ambulance_type") or "ALS (Advanced Life Support)").strip()
    station_area = (data.get("station_area") or "").strip()
    provider_id = (data.get("provider_id") or "").strip() or None
    driver_id = (data.get("driver_id") or "").strip() or None
    service_provider_name = (data.get("service_provider_name") or "").strip()
    contact_phone = (data.get("contact_phone") or g.current_user.get("phone") or "").strip()
    equipment = data.get("equipment") or ["AED", "Oxygen", "First Aid"]
    gps_source = "browser_gps" if coords else "uninitialized"
    gps_label = "REGISTERED STATION GPS" if coords else "AWAITING REAL GPS"

    user = g.current_user
    hospital_id = str(data.get("hospital_id") or "").strip() or None
    with get_db_session() as db:
        requested_driver = db.get(AmbulanceDriver, driver_id) if driver_id else None
        # Who may register for whom: a driver only their own unit (their hospital), a hospital admin
        # only for a hospital they manage, the super admin anything. Other staff cannot register units.
        if is_super_admin(user):
            hospital_id = hospital_id or (requested_driver.hospital_id if requested_driver else None)
        elif has_role(user, ROLE_HOSPITAL_ADMIN):
            hospital_id = hospital_id or (requested_driver.hospital_id if requested_driver else None) or user.get("hospital_id")
            if not hospital_id or hospital_id not in managed_hospital_ids(user):
                return jsonify({"error": "Choose a hospital you administer (hospital_id)", "error_code": "FORBIDDEN_OWNERSHIP"}), 403
        elif is_ambulance_driver(user):
            own_driver = db.query(AmbulanceDriver).filter(AmbulanceDriver.user_id == user["id"]).first()
            if driver_id and (not own_driver or own_driver.id != driver_id):
                return jsonify({"error": "Drivers can only register an ambulance for themselves", "error_code": "FORBIDDEN_OWNERSHIP"}), 403
            # Link the driver's profile when it is not already linked to another unit; either way the
            # registering driver operates the new unit (unit_driver_user_id below).
            if not driver_id and own_driver and not db.query(AmbulanceUnit).filter(AmbulanceUnit.driver_id == own_driver.id).first():
                driver_id = own_driver.id
            hospital_id = user.get("hospital_id")
        else:
            return jsonify({"error": "Only drivers, hospital administrators or the super admin can register ambulances"}), 403

        if db.query(AmbulanceUnit).filter(AmbulanceUnit.vehicle_number == vehicle_number).first():
            return jsonify({"error": "Ambulance vehicle_number already registered"}), 409

        # Foreign keys need the SQL hospital ID; legacy IDs (hosp-1) map to their SQL twin (hfr-hosp-1).
        sql_hospital_id = resolve_sql_hospital_id(db, hospital_id)
        if hospital_id and not sql_hospital_id and has_role(user, ROLE_HOSPITAL_ADMIN):
            # Otherwise the vehicle would be saved without a hospital and disappear from everyone's list.
            return jsonify({"error": "Complete your hospital profile first, then add vehicles.", "error_code": "HOSPITAL_PROFILE_MISSING"}), 409
        if driver_id:
            driver = db.get(AmbulanceDriver, driver_id)
            if not driver or not driver.is_active:
                return jsonify({"error": "A valid active ambulance driver is required"}), 422
            if (
                has_role(user, ROLE_HOSPITAL_ADMIN)
                and not is_super_admin(user)
                and resolve_sql_hospital_id(db, driver.hospital_id) != sql_hospital_id
            ):
                return jsonify({"error": "This driver does not belong to the selected hospital", "error_code": "FORBIDDEN_OWNERSHIP"}), 403
            if db.query(AmbulanceUnit).filter(AmbulanceUnit.driver_id == driver_id).first():
                return jsonify({"error": "This driver is already assigned to an ambulance"}), 409
            unit_driver_user_id = driver.user_id
        else:
            unit_driver_user_id = user["id"] if is_ambulance_driver(user) else None

        provider_verified = False
        if provider_id:
            prov = db.get(AmbulanceProvider, provider_id)
            if prov and prov.listing_source and not is_super_admin(user):
                # A publicly listed operator (e.g. the state 108 service) has no SMARTCARE account:
                # nobody else may register a vehicle in its name.
                return jsonify({"error": "This operator is a public listing. Only the super admin can link vehicles to it.", "error_code": "FORBIDDEN_OWNERSHIP"}), 403
            if prov:
                provider_verified = bool(prov.is_verified and not prov.is_mock_data)
                if not service_provider_name:
                    service_provider_name = prov.organization_name

        ver_status = "verified" if provider_verified else "pending_verification"
        now_dt = datetime.now(timezone.utc) if coords else None
        db.add(
            AmbulanceUnit(
                id=amb_id,
                vehicle_number=vehicle_number,
                ambulance_type=amb_type,
                station_area=station_area,
                hospital_id=sql_hospital_id,
                driver_id=driver_id,
                provider_id=provider_id,
                service_provider_name=service_provider_name or "Registered Partner EMS",
                contact_phone=contact_phone,
                equipment=equipment,
                is_available=True,
                gps_source=gps_source,
                current_lat=lat,
                current_lng=lng,
                last_gps_update=now_dt,
                verification_status=ver_status,
                is_verified=provider_verified,
                is_mock_data=False,
            )
        )
        if lat is not None and lng is not None:
            db.add(
                AmbulanceLocation(
                    id=f"aloc-{amb_id}",
                    ambulance_id=amb_id,
                    vehicle_number=vehicle_number,
                    driver_user_id=unit_driver_user_id,
                    latitude=lat,
                    longitude=lng,
                    gps_source=gps_source,
                    gps_label=gps_label,
                    is_available=True,
                )
            )

    amb_doc = firebase_gw.store.set_doc(
        "ambulances",
        amb_id,
        {
            "id": amb_id,
            "driver_user_id": unit_driver_user_id,
            "hospital_id": sql_hospital_id or hospital_id,
            "driver_name": data.get("driver_name") or (user["full_name"] if unit_driver_user_id == user["id"] else "Driver not assigned"),
            "paramedic_name": data.get("paramedic_name", "EMT Crew"),
            "vehicle_number": vehicle_number,
            "ambulance_type": amb_type,
            "station_area": station_area or "Information not available",
            "provider_id": provider_id,
            "service_provider_name": service_provider_name or "Registered Partner EMS",
            "provider_verified": provider_verified,
            "verification_status": ver_status,
            "is_verified": provider_verified,
            "contact_phone": contact_phone,
            "equipment": equipment,
            "lat": lat,
            "lng": lng,
            "speed_kmh": 0,
            "heading_deg": 0,
            "is_available": True,
            "current_trip_id": None,
            "gps_source": gps_source,
            "gps_label": gps_label,
            "last_location_update": utc_now_iso() if coords else None,
            "data_classification": DATA_LIVE if coords else "REGISTERED",
        },
    )
    return jsonify({"ambulance": amb_doc}), 201


@emergency_bp.patch("/ambulance/<ambulance_id>/availability")
@require_auth(roles=FLEET_ROLES)
def toggle_ambulance_availability(ambulance_id: str):
    amb = firebase_gw.store.get_doc("ambulances", ambulance_id)
    if not amb:
        return jsonify({"error": "Ambulance not found"}), 404
    if not can_operate_ambulance(g.current_user, ambulance_id):
        return jsonify({"error": "Only this ambulance's driver or its hospital administrator can change its availability", "error_code": "FORBIDDEN_OWNERSHIP"}), 403
    data = request.get_json(silent=True) or {}
    avail = bool(data.get("is_available", not amb.get("is_available", True)))
    updated = firebase_gw.store.set_doc("ambulances", ambulance_id, {"is_available": avail}, merge=True)
    with get_db_session() as db:
        unit = db.get(AmbulanceUnit, ambulance_id)
        if unit:
            unit.is_available = avail
        loc = db.query(AmbulanceLocation).filter(AmbulanceLocation.ambulance_id == ambulance_id).first()
        if loc:
            loc.is_available = avail
    return jsonify({"ambulance": updated}), 200


def _resolve_socket_user(token: str) -> dict | None:
    """Same checks as require_auth (signature, expiry, revocation, active SQL account)."""
    user, _claims, error = authenticate_token(str(token or ""))
    return None if error else user


def _texts_of(data) -> dict:
    """The text fields of a live message; anything of another shape counts as not sent."""
    return {k: v for k, v in data.items() if isinstance(v, str)} if isinstance(data, dict) else {}


def register_emergency_sockets(socketio):
    @socketio.on("join_trip_tracking")
    def on_join_trip(data=None):
        # The trip room carries the (DEMO) ambulance position, status and ETA. It is not public: joining
        # needs a signed-in viewer allowed to see the trip, or the patient's signed share link.
        data = _texts_of(data)
        trip_id = str(data.get("trip_id") or "")
        trip = firebase_gw.store.get_doc("trips", trip_id) if trip_id else None
        if not trip or not _can_open_trip_link(trip, str(data.get("share") or ""), str(data.get("token") or "")):
            emit("trip_tracking_error", {"error": "Live tracking session not found, or you are not allowed to follow it"})
            return
        join_room(f"trip:{trip_id}")
        emit("trip_tracking_joined", {"trip_id": trip_id})

    @socketio.on("leave_trip_tracking")
    def on_leave_trip(data=None):
        trip_id = _texts_of(data).get("trip_id")
        if trip_id:
            leave_room(f"trip:{trip_id}")

    @socketio.on("join_fleet_dispatch")
    def on_join_fleet(data=None):
        """Dispatch feed with patient details: authenticated hospital admins/staff get their own
        hospitals' rooms, super admins the all-hospitals room. Anyone else is refused."""
        user = _resolve_socket_user(_texts_of(data).get("token", ""))
        if not user:
            emit("fleet_dispatch_error", {"error": "Authentication is required for the dispatch feed"})
            return
        if is_super_admin(user):
            joined = [DISPATCH_ALL_ROOM]
        else:
            joined = [dispatch_room_for_hospital(h) for h in sorted(trip_hospital_ids(user))]
        if not joined:
            emit("fleet_dispatch_error", {"error": "This account is not linked to a hospital"})
            return
        for room in joined:
            join_room(room)
        emit("fleet_dispatch_joined", {"rooms": len(joined)})

    @socketio.on("join_ambulance_booking")
    def on_join_ambulance_booking(data=None):
        data = _texts_of(data)
        user = _resolve_socket_user(data.get("token", ""))
        booking_id = (data.get("booking_id") or "").strip()
        if not user or not booking_id:
            emit("booking_tracking_error", {"error": "Valid authentication and booking id are required"})
            return
        with get_db_session() as db:
            booking = db.get(AmbulanceBooking, booking_id)
            if not booking:
                emit("booking_tracking_error", {"error": "Booking not found"})
                return
            if not _booking_viewer(db, user, booking):
                emit("booking_tracking_error", {"error": "You are not allowed to track this booking"})
                return
        join_room(f"ambulance_booking:{booking_id}")
        emit("booking_tracking_joined", {"booking_id": booking_id})

    @socketio.on("join_ambulance_driver_queue")
    def on_join_ambulance_driver_queue(data=None):
        data = _texts_of(data)
        user = _resolve_socket_user(data.get("token", ""))
        if not user or not is_ambulance_driver(user):
            emit("booking_tracking_error", {"error": "Verified driver authentication is required"})
            return
        with get_db_session() as db:
            driver = _registered_driver(db, user.get("id", ""))
            if not driver:
                emit("booking_tracking_error", {"error": "Verified driver profile is required"})
                return
        join_room("ambulance:drivers")
        emit("driver_queue_joined", {"driver_id": driver.id})
