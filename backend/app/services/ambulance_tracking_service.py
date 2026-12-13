"""Real-time ambulance tracking for SQL ambulance bookings (Stage 6).

Rules this module keeps:
- A position comes only from the assigned driver's device (browser Geolocation API). Nothing here
  creates, moves, interpolates or smooths coordinates.
- A road route comes from the configured router (OSRM or OpenRouteService) when it answers. Otherwise
  the answer is a straight line clearly labelled APPROXIMATE, never a made-up road.
- A location older than STALE_AFTER_SECONDS is reported as stale, older than LOST_AFTER_SECONDS as a
  lost connection. The last known position is still shown with its age, never as current.
- Tracking data goes only to the owning patient, the assigned driver, staff of the destination
  hospital and super admins (and, with the patient's explicit share link, a limited public view
  without pickup address, pickup coordinates or contact numbers).
"""
from __future__ import annotations

import math
import threading
import time
from datetime import datetime, timezone
from typing import Any, Optional

from flask import current_app
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

STALE_AFTER_SECONDS = 30
LOST_AFTER_SECONDS = 120
UPDATE_INTERVAL_SECONDS = 4  # the driver app sends a fix every 3-5 s while sharing
APPROX_SPEED_KMH = 30.0
SHARE_MAX_AGE_SECONDS = 4 * 3600
ROUTE_REFRESH_SECONDS = 60
ROUTE_REFRESH_METRES = 150
MAX_DEVICE_CLOCK_AHEAD_SECONDS = 60
MAX_FIX_AGE_SECONDS = 600

ACTIVE_BOOKING_STATUSES = {"accepted", "on_the_way", "arrived", "patient_picked_up", "reached_hospital"}
ENDED_BOOKING_STATUSES = {"completed", "cancelled", "rejected"}
GPS_STATUSES = {"sharing", "permission_denied", "unavailable", "stopped"}
# Roads, not a straight line. The last one: the stored roads around the university.
REAL_ROUTE_PROVIDERS = {"osrm": "Road route from OSRM", "openrouteservice": "Road route from OPENROUTESERVICE", "local_roads": "Road route on OpenStreetMap roads"}

STATE_LABELS = {
    "WAITING_FOR_DRIVER": "Waiting for a verified driver to accept",
    "DRIVER_ASSIGNED": "Driver assigned - waiting for the driver to start sharing location",
    "GPS_PERMISSION_REQUIRED": "Driver's GPS is off or permission was denied",
    "LIVE_TRACKING": "Live tracking",
    "LOCATION_STALE": "Location is stale - showing the last known position",
    "CONNECTION_LOST": "Connection to the ambulance lost - showing the last known position",
    "ARRIVED_AT_PICKUP": "Ambulance arrived at the pickup point",
    "PATIENT_PICKED_UP": "Patient picked up - on the way to hospital",
    "ARRIVED_AT_HOSPITAL": "Arrived at the hospital",
    "COMPLETED": "Trip completed",
    "CANCELLED": "Booking cancelled",
}

REAL_GPS_LABEL = "REAL DRIVER BROWSER GPS"  # same text the booking flow already stores and shows
PROTOTYPE_DISCLAIMER = (
    "This is a college project prototype, not an operational emergency dispatch service. "
    "For real emergencies in India, call 112."
)
APPROXIMATE_ROUTE_LABEL = (
    "APPROXIMATE: straight-line distance, not a road route. The ETA assumes an average of 30 km/h."
)


# --- time helpers ----------------------------------------------------------------------------

def utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def age_seconds(dt: Optional[datetime], now: Optional[datetime] = None) -> Optional[int]:
    dt = utc(dt)
    if dt is None:
        return None
    now = now or datetime.now(timezone.utc)
    return max(0, int((now - dt).total_seconds()))


def parse_device_timestamp(value: Any, now: Optional[datetime] = None) -> tuple[Optional[datetime], Optional[str]]:
    """Accept an ISO-8601 string or epoch milliseconds. Returns (timestamp, error)."""
    if value in (None, ""):
        return None, None
    now = now or datetime.now(timezone.utc)
    try:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            ts = datetime.fromtimestamp(float(value) / 1000.0, tz=timezone.utc)
        else:
            ts = utc(datetime.fromisoformat(str(value).strip().replace("Z", "+00:00")))
    except (TypeError, ValueError, OverflowError, OSError):
        return None, "recorded_at must be an ISO-8601 time or epoch milliseconds"
    if (ts - now).total_seconds() > MAX_DEVICE_CLOCK_AHEAD_SECONDS:
        return None, "recorded_at is in the future; check the device clock"
    if (now - ts).total_seconds() > MAX_FIX_AGE_SECONDS:
        return None, "recorded_at is more than 10 minutes old; send a fresh GPS fix"
    return ts, None


# --- state -----------------------------------------------------------------------------------

def gps_health(age: Optional[int]) -> str:
    if age is None:
        return "NONE"
    if age > LOST_AFTER_SECONDS:
        return "LOST"
    if age > STALE_AFTER_SECONDS:
        return "STALE"
    return "LIVE"


def tracking_state(status: str, *, last_location_at: Optional[datetime], gps_status: Optional[str], now: Optional[datetime] = None) -> str:
    """One of the eleven tracking states, from the booking status and the GPS freshness."""
    if status == "requested":
        return "WAITING_FOR_DRIVER"
    if status in {"cancelled", "rejected"}:
        return "CANCELLED"
    if status == "completed":
        return "COMPLETED"
    if status == "reached_hospital":
        return "ARRIVED_AT_HOSPITAL"
    if status == "arrived":
        return "ARRIVED_AT_PICKUP"
    # Moving legs (accepted / on_the_way / patient_picked_up): GPS health decides.
    if gps_status in {"permission_denied", "unavailable"}:
        return "GPS_PERMISSION_REQUIRED"
    health = gps_health(age_seconds(last_location_at, now))
    if health == "NONE":
        return "PATIENT_PICKED_UP" if status == "patient_picked_up" else "DRIVER_ASSIGNED"
    if health == "LOST":
        return "CONNECTION_LOST"
    if health == "STALE":
        return "LOCATION_STALE"
    return "PATIENT_PICKED_UP" if status == "patient_picked_up" else "LIVE_TRACKING"


def route_target(status: str) -> Optional[str]:
    if status in {"accepted", "on_the_way"}:
        return "pickup"
    if status in {"arrived", "patient_picked_up"}:
        return "hospital"
    return None


# --- routes ----------------------------------------------------------------------------------

def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1 - a)))


def straight_line_estimate(origin: tuple[float, float], dest: tuple[float, float]) -> dict[str, Any]:
    km = haversine_km(origin[0], origin[1], dest[0], dest[1])
    return {
        "source": "straight_line_estimate",
        "is_approximate": True,
        "label": APPROXIMATE_ROUTE_LABEL,
        "distance_km": round(km, 2),
        "eta_minutes": max(1, int(round(km / APPROX_SPEED_KMH * 60))) if km > 0.05 else 0,
        "waypoints": [{"lat": origin[0], "lng": origin[1]}, {"lat": dest[0], "lng": dest[1]}],
    }


_ROUTE_CACHE: dict[str, tuple[float, tuple[float, float], tuple[float, float], dict[str, Any]]] = {}
_ROUTE_LOCK = threading.Lock()


def road_route(origin: tuple[float, float], dest: tuple[float, float], *, cache_key: Optional[str] = None) -> dict[str, Any]:
    """Road route from the configured router, else the labelled straight-line estimate.

    With a cache_key (one per booking and leg) the route is reused until the ambulance has moved more
    than ROUTE_REFRESH_METRES or ROUTE_REFRESH_SECONDS have passed, so tracking viewers do not flood
    the public OSRM server or the route log table.
    """
    from app.config.settings import settings

    now = time.monotonic()
    if cache_key:
        with _ROUTE_LOCK:
            cached = _ROUTE_CACHE.get(cache_key)
        if cached:
            stamp, c_origin, c_dest, result = cached
            moved_m = haversine_km(origin[0], origin[1], c_origin[0], c_origin[1]) * 1000
            if now - stamp < ROUTE_REFRESH_SECONDS and moved_m < ROUTE_REFRESH_METRES and c_dest == dest:
                return result

    result = None
    if settings.LOCAL_ROADS_ENABLED or (settings.OSM_ENABLE_EXTERNAL_APIS and settings.OSM_ROUTING_PROVIDER in REAL_ROUTE_PROVIDERS):
        try:
            from app.services.osm_service import osm_service

            route = osm_service.compute_route(
                origin_lat=origin[0], origin_lng=origin[1], dest_lat=dest[0], dest_lng=dest[1], travel_mode="DRIVE"
            )
        except Exception:  # router down or timed out: fall back to the labelled estimate
            route = None
        if route and route.get("provider") in REAL_ROUTE_PROVIDERS and len(route.get("waypoints") or []) >= 2:
            result = {
                "source": route["provider"],
                "is_approximate": False,
                "label": REAL_ROUTE_PROVIDERS[route["provider"]],
                "distance_km": route.get("distance_km"),
                "eta_minutes": route.get("eta_minutes"),
                "waypoints": route["waypoints"],
            }
    if result is None:
        result = straight_line_estimate(origin, dest)
    if cache_key:
        with _ROUTE_LOCK:
            if len(_ROUTE_CACHE) > 2000:
                _ROUTE_CACHE.clear()
            _ROUTE_CACHE[cache_key] = (now, origin, dest, result)
    return result


def clear_route_cache() -> None:
    with _ROUTE_LOCK:
        _ROUTE_CACHE.clear()


# --- share links -----------------------------------------------------------------------------

def _serializer(kind: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt=f"smartcare-tracking-share-{kind}")


def make_share_token(kind: str, resource_id: str) -> str:
    return _serializer(kind).dumps({"id": resource_id})


def read_share_token(kind: str, token: str, max_age: int = SHARE_MAX_AGE_SECONDS) -> Optional[str]:
    if not token or len(token) > 512:
        return None
    try:
        data = _serializer(kind).loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None
    return data.get("id") if isinstance(data, dict) else None


# --- payload ---------------------------------------------------------------------------------

def latest_session_fix(db, session) -> Any:
    from app.db.models import LocationUpdate

    if session is None:
        return None
    return (
        db.query(LocationUpdate)
        .filter(LocationUpdate.session_id == session.id)
        .order_by(LocationUpdate.recorded_at.desc())
        .first()
    )


def build_booking_tracking(db, booking, *, viewer: str, include_route: bool = True, now: Optional[datetime] = None) -> dict[str, Any]:
    """Tracking view of one booking. viewer: patient | driver | hospital | admin | shared."""
    from app.db.models import AmbulanceDriver, AmbulanceTrackingSession, AmbulanceUnit, Hospital

    now = now or datetime.now(timezone.utc)
    shared = viewer == "shared"
    hospital = db.get(Hospital, booking.destination_hospital_id)
    unit = db.get(AmbulanceUnit, booking.ambulance_id) if booking.ambulance_id else None
    driver = db.get(AmbulanceDriver, booking.driver_id) if booking.driver_id else None
    session = (
        db.query(AmbulanceTrackingSession).filter(AmbulanceTrackingSession.trip_id == booking.id).first()
        if booking.driver_id
        else None
    )
    active = booking.status in ACTIVE_BOOKING_STATUSES
    fix = latest_session_fix(db, session) if active else None
    last_at = (session.last_location_at if session else None) or (
        (fix.device_timestamp or fix.recorded_at) if fix else None
    )
    gps_status = session.gps_status if session else None
    state = tracking_state(booking.status, last_location_at=last_at if fix else None, gps_status=gps_status, now=now)
    age = age_seconds(last_at, now) if fix else None

    position = None
    if fix is not None:
        position = {
            "lat": fix.latitude,
            "lng": fix.longitude,
            "accuracy_m": fix.accuracy_m,
            "speed_kmh": (round(fix.speed_kmh, 1) if fix.speed_reported is not False else None),
            "heading_deg": fix.heading_deg,
            "recorded_at": utc(last_at).isoformat() if last_at else None,
            "received_at": utc(fix.recorded_at).isoformat() if fix.recorded_at else None,
            "age_seconds": age,
            "gps_source": fix.gps_source,
            "gps_label": REAL_GPS_LABEL if fix.gps_source == "browser_gps" else fix.gps_source,
        }

    hospital_point = (
        (hospital.latitude, hospital.longitude)
        if hospital and hospital.latitude is not None and hospital.longitude is not None
        else None
    )
    target = route_target(booking.status)
    remaining = None
    if include_route and position and target:
        dest = (booking.pickup_lat, booking.pickup_lng) if target == "pickup" else hospital_point
        if dest:
            remaining = {
                "target": target,
                **road_route((position["lat"], position["lng"]), dest, cache_key=f"{booking.id}:{target}"),
            }

    show_contact = active and viewer in {"patient", "hospital", "admin"}
    payload: dict[str, Any] = {
        "booking": {
            "id": booking.id,
            "booking_id": booking.booking_code,
            "status": booking.status,
            "destination_hospital_name": hospital.name if hospital else "Hospital information unavailable",
            "hospital_lat": hospital_point[0] if hospital_point else None,
            "hospital_lng": hospital_point[1] if hospital_point else None,
            "vehicle_number": unit.vehicle_number if unit else None,
            "ambulance_type": unit.ambulance_type if unit else None,
            "driver_name": driver.full_name if driver else None,
            "driver_phone": (driver.phone or None) if (driver and show_contact) else None,
            "accepted_at": utc(booking.accepted_at).isoformat() if booking.accepted_at else None,
            "updated_at": utc(booking.updated_at).isoformat() if booking.updated_at else None,
        },
        "tracking": {
            "state": state,
            "state_label": STATE_LABELS[state],
            "gps_health": gps_health(age) if fix else "NONE",
            "gps_status": gps_status,
            "tracking_active": active,
            "position": position,
            "remaining": remaining,
            "stale_after_seconds": STALE_AFTER_SECONDS,
            "lost_after_seconds": LOST_AFTER_SECONDS,
            "update_interval_seconds": UPDATE_INTERVAL_SECONDS,
            "mode": "REAL_GPS",
            "is_demo": False,
        },
        "disclaimer": PROTOTYPE_DISCLAIMER,
        "viewer": viewer,
    }
    if not shared:
        payload["booking"].update(
            {
                "emergency_type": booking.emergency_type,
                "pickup_lat": booking.pickup_lat,
                "pickup_lng": booking.pickup_lng,
                "pickup_address": booking.pickup_address,
            }
        )
    else:
        payload["privacy_notice"] = (
            "Shared view: the pickup address, pickup coordinates and contact numbers are not shown. "
            "The link stops showing the ambulance when the trip ends."
        )
    return payload
