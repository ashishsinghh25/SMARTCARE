"""The SIMULATED ambulance fleet around Sapthagiri NPS University.

Everything here is a demonstration: vehicles, drivers and positions are invented, nothing is sent to a
real ambulance or hospital, and the records live in their own collections (demo_fleet,
demo_fleet_bookings). Real units and bookings are the SQL tables of the ambulance module; the two never mix.

There is no background job. The fleet has a clock, and a position is calculated from that clock when
somebody looks: a vehicle is "n metres along its road since second x". So the simulation costs nothing
while nobody watches, it survives a restart, and it goes on at the right place afterwards.

Patrols follow stored real roads (data/demo_fleet). The way to the pickup, to the hospital and back is
asked from the road router once per booking; without an answer it is a straight line, marked approximate.
"""
from __future__ import annotations

import json
import math
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Optional

from app.config.settings import settings
from app.services.firebase_service import firebase_gw
from app.services.osm_service import haversine_km, osm_service

DATA = Path(__file__).resolve().parents[2] / "data"
STATE_COLLECTION, STATE_ID = "demo_fleet", "state"
BOOKINGS_COLLECTION = "demo_fleet_bookings"

MIN_SIZE, MAX_SIZE, DEFAULT_SIZE = 10, 20, 15
MIN_RADIUS_KM, MAX_RADIUS_KM, DEFAULT_RADIUS_KM = 3.0, 8.0, 5.0
SPEEDS, DEFAULT_SPEED = (1, 2, 5, 10, 20), 5
PICKUP_LIMIT_KM = 12.0  # a pickup further away would have no demo ambulance near it

PREPARE_SECONDS, BOARDING_SECONDS, HANDOVER_SECONDS = 20, 60, 45  # simulated time
ROUTE_WAIT_SECONDS = 40  # real time after which a booking without an answer of the router goes on
STEP_SECONDS, STEPS_AHEAD = 0.5, 7  # positions sent ahead, so the map moves smoothly between two requests

GPS_LABEL = "DEMO / SIMULATED"
NOTICE = "SIMULATED DEMONSTRATION. These ambulances, drivers and positions are not real and nobody is sent. In an emergency call 112."

RUNNING, PAUSED, STOPPED = "running", "paused", "stopped"
DRIVER_NAMES = (
    "Arjun", "Meera", "Kiran", "Divya", "Suresh", "Lakshmi", "Naveen", "Asha", "Prakash", "Kavya",
    "Ramesh", "Anitha", "Vinod", "Pooja", "Manoj", "Rekha", "Harish", "Nisha", "Ganesh", "Deepa",
)  # fmt: skip
TYPES = ("Basic life support (BLS)", "Advanced life support (ALS)", "Patient transport")

# status of a booking -> (title, note in the timeline, status of its ambulance)
STEPS = {
    "requested": ("Demo request received", "", None),
    "accepted": ("Nearest demo ambulance assigned", "Assigned by the simulation. No real driver was contacted.", "assigned"),
    "on_the_way": ("On the way to the pickup point", "", "to_pickup"),
    "arrived": ("Arrived at the pickup point", "", "at_pickup"),
    "patient_picked_up": ("On the way to the hospital", "", "to_hospital"),
    "reached_hospital": ("Reached the hospital", "Simulated handover. The hospital was not contacted.", "at_hospital"),
    "completed": ("Demonstration completed", "The demo ambulance is available again.", None),
    "cancelled": ("Demonstration cancelled", "", None),
}
DRIVING_STEPS = ("on_the_way", "arrived", "patient_picked_up", "reached_hospital", "completed")


class FleetError(Exception):
    """A request the fleet cannot fulfil: (text for the user, code, HTTP status)."""

    def __init__(self, message: str, code: str, status: int = 409) -> None:
        super().__init__(message)
        self.message, self.code, self.status = message, code, status


def _now() -> float:
    return time.time()


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


# --- Roads -------------------------------------------------------------------------------------


class Road:
    """A line of points with the length up to each point."""

    def __init__(self, points: list, seconds: float) -> None:
        self.points, self.seconds = points, max(1.0, float(seconds))
        self.reach = [0.0]
        for (lat1, lng1), (lat2, lng2) in zip(points, points[1:]):
            dy, dx = (lat2 - lat1) * 110_574, (lng2 - lng1) * 111_320 * math.cos(math.radians(lat1))
            self.reach.append(self.reach[-1] + math.hypot(dx, dy))
        self.metres = self.reach[-1]
        self.speed = self.metres / self.seconds  # metres per second

    def at(self, metres: float) -> tuple[float, float, int]:
        """(lat, lng, heading in degrees) after this many metres."""
        metres = min(max(metres, 0.0), self.metres)
        low, high = 0, len(self.points) - 1
        while high - low > 1:
            middle = (low + high) // 2
            low, high = (middle, high) if self.reach[middle] <= metres else (low, middle)
        (lat1, lng1), (lat2, lng2) = self.points[low], self.points[high]
        part = self.reach[high] - self.reach[low]
        k = (metres - self.reach[low]) / part if part else 0.0
        heading = math.degrees(math.atan2((lng2 - lng1) * math.cos(math.radians(lat1)), lat2 - lat1)) % 360
        return lat1 + (lat2 - lat1) * k, lng1 + (lng2 - lng1) * k, int(heading)


def _centre() -> dict[str, Any]:
    return _directory()["centre"]


@lru_cache(maxsize=1)
def _directory() -> dict[str, Any]:
    return json.loads((DATA / "directory" / "sapthagiri_10km.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _road_file() -> dict[str, Any]:
    return json.loads((DATA / "demo_fleet" / "sapthagiri_routes.json").read_text(encoding="utf-8"))


def _from_centre(lat: float, lng: float) -> float:
    centre = _centre()
    return haversine_km(centre["latitude"], centre["longitude"], lat, lng)


@lru_cache(maxsize=1)
def _loops() -> list[tuple[Road, str, float]]:
    """(road, name of the area, largest distance from the university) of every stored patrol."""
    return [(Road(l["points"], l["seconds"]), l["area"], max(_from_centre(*p) for p in l["points"])) for l in _road_file()["loops"]]


@lru_cache(maxsize=32)
def _spread(radius_km: float) -> tuple[int, ...]:
    """The patrols inside the radius, each next one as far as possible from the ones before it.

    A bigger fleet therefore keeps the places of the smaller one and only adds vehicles."""
    loops = _loops()
    free = [i for i, (_, _, reach) in enumerate(loops) if reach <= radius_km]
    chosen = [min(free, key=lambda i: _from_centre(*loops[i][0].points[0]))]
    free.remove(chosen[0])
    while free and len(chosen) < MAX_SIZE:
        best = max(free, key=lambda i: min(haversine_km(*loops[i][0].points[0], *loops[c][0].points[0]) for c in chosen))
        chosen.append(best)
        free.remove(best)
    return tuple(chosen)


@lru_cache(maxsize=1)
def destinations() -> tuple[dict[str, Any], ...]:
    """Real hospitals that state a 24-hour emergency department. They are only a place on the map here."""
    return tuple(
        {"id": f["id"], "name": f["name"], "lat": f["latitude"], "lng": f["longitude"]}
        for f in _directory()["facilities"]
        if f.get("emergency_24x7") and f.get("latitude") is not None
    )


def options() -> dict[str, Any]:
    centre = _centre()
    return {
        "reference": {"name": "Sapthagiri NPS University", "address": centre["address"], "lat": centre["latitude"], "lng": centre["longitude"], "source": centre["position_source"]},
        "places": [{k: p[k] for k in ("name", "lat", "lng")} for p in _road_file()["places"]],
        "destinations": list(destinations()),
        "pickup_limit_km": PICKUP_LIMIT_KM,
        "size": {"min": MIN_SIZE, "max": MAX_SIZE},
        "radius_km": {"min": MIN_RADIUS_KM, "max": MAX_RADIUS_KM},
        "speeds": list(SPEEDS),
        "attribution": _road_file()["attribution"],
        "notice": NOTICE,
    }


# --- The state: settings, clock, units, running bookings ------------------------------------------


def _home(n: int, radius_km: float, since: float = 0.0) -> dict[str, Any]:
    loop = _spread(radius_km)[n - 1]
    # Vehicles start at different places of their loops, so they never turn all at the same moment.
    return {"n": n, "loop": loop, "phase": "patrol", "since": since, "offset": round(_loops()[loop][0].metres * ((n * 0.37) % 1), 1)}


def _new_state(**settings_kept: Any) -> dict[str, Any]:
    state = {
        "enabled": settings.SEED_DEMO_DATA,
        "size": DEFAULT_SIZE,
        "radius_km": DEFAULT_RADIUS_KM,
        "speed": DEFAULT_SPEED,
        "status": RUNNING,
        "clock": 0.0,
        "clock_at": _now(),
        "active": {},
        **settings_kept,
    }
    state["units"] = [_home(n, state["radius_km"]) for n in range(1, state["size"] + 1)]
    return state


def _clock(state: dict[str, Any], now: float) -> float:
    passed = max(0.0, now - state["clock_at"]) if state["status"] == RUNNING else 0.0
    return state["clock"] + passed * state["speed"]


def _unit_of(state: dict[str, Any], booking: dict[str, Any]) -> dict[str, Any]:
    return next(u for u in state["units"] if u["n"] == booking["unit"])


def _legs(booking: dict[str, Any]) -> dict[str, Road]:
    return {name: Road(leg["points"], leg["seconds"]) for name, leg in booking["legs"].items()}


def _place(state: dict[str, Any], unit: dict[str, Any], t: float) -> tuple[float, float, int, float]:
    """(lat, lng, heading, speed in km/h) of a unit at second t of the fleet clock."""
    if unit["phase"] == "trip":
        booking = state["active"][unit["booking"]]
        if not booking.get("legs"):  # assigned, waiting for the route: it stands where it was
            return unit["lat"], unit["lng"], unit["heading"], 0.0
        legs, marks = _legs(booking), booking["marks"]
        if t < marks["patient_picked_up"]:
            road, start = legs["to_pickup"], marks["on_the_way"]
        else:
            road, start = legs["to_hospital"], marks["patient_picked_up"]
        driven = (t - start) * road.speed
        return (*road.at(driven), road.speed * 3.6 if 0 < driven < road.metres else 0.0)
    if unit["phase"] == "returning":
        road = Road(unit["path"]["points"], unit["path"]["seconds"])
        if t < unit["since"] + road.seconds:
            return (*road.at((t - unit["since"]) * road.speed), road.speed * 3.6)
        unit = {**unit, "offset": 0.0, "since": unit["since"] + road.seconds}
    road = _loops()[unit["loop"]][0]
    return (*road.at((unit["offset"] + (t - unit["since"]) * road.speed) % road.metres), road.speed * 3.6)


def _finish(state: dict[str, Any], booking: dict[str, Any], status: str, at: float, t: float, note: str = "") -> None:
    """End a booking and free its ambulance, which drives back to its own area."""
    unit = _unit_of(state, booking)
    lat, lng, heading, _ = _place(state, unit, t)
    home = _loops()[unit["loop"]][0].points[0]
    legs = booking.pop("legs", None) or {}
    for key in ("phase", "booking", "lat", "lng", "heading", "path"):
        unit.pop(key, None)
    if status == "completed":
        path = legs["to_home"]
    elif haversine_km(lat, lng, *home) < 0.03:
        path = None
    else:  # cancelled on the way: there is no route from here, so it is an approximate straight line
        path = _straight((lat, lng), home)
    unit.update({"phase": "returning", "since": t, "path": path} if path else {"phase": "patrol", "since": t, "offset": 0.0})

    _step(booking, status, at, note)
    booking["finished_at"] = _iso(at)
    booking.pop("marks", None)
    # The history needs no exact pickup point: about 1 km is enough.
    booking["pickup"] = {**booking["pickup"], "lat": round(booking["pickup"]["lat"], 2), "lng": round(booking["pickup"]["lng"], 2)}
    del state["active"][booking["id"]]
    firebase_gw.store.set_doc(BOOKINGS_COLLECTION, booking["id"], booking)


def _step(booking: dict[str, Any], status: str, at: float, note: str = "") -> None:
    title, usual_note, _ = STEPS[status]
    booking["status"] = status
    booking["timeline"].append({"status": status, "label": title, "note": note or usual_note or None, "timestamp": _iso(at)})


def _advance(state: dict[str, Any], now: float) -> bool:
    """Do everything that became due since the last look. Returns whether something changed."""
    t, changed = _clock(state, now), False

    def real_time(mark: float) -> float:
        return now - max(0.0, t - mark) / state["speed"] if state["status"] == RUNNING else now

    for booking in list(state["active"].values()):
        if not booking.get("legs"):
            if state["status"] == RUNNING and now - booking["created_epoch"] > ROUTE_WAIT_SECONDS:
                _set_legs(state, booking, _straight_legs(state, booking), now)
                changed = True
            continue
        for status in DRIVING_STEPS[DRIVING_STEPS.index(booking["status"]) + 1 if booking["status"] in DRIVING_STEPS else 0 :]:
            mark = booking["marks"][status]
            if mark > t:
                break
            changed = True
            if status == "completed":
                _finish(state, booking, status, real_time(mark), mark)
            else:
                _step(booking, status, real_time(mark))
    for unit in state["units"]:
        if unit["phase"] == "returning" and unit["since"] + unit["path"]["seconds"] <= t:
            unit.update({"phase": "patrol", "since": unit["since"] + unit["path"]["seconds"], "offset": 0.0})
            del unit["path"]
            changed = True
    return changed


def _with_state(work: Callable[[dict[str, Any], float], Any], save: bool = True) -> Any:
    """Load the state, bring it up to date, work with it and save it. One caller at a time."""

    def run(store):
        now = _now()
        state = store.get_doc(STATE_COLLECTION, STATE_ID)
        changed = state is None
        state = state or _new_state()
        changed = _advance(state, now) or changed
        result = work(state, now)
        if save or changed:
            store.set_doc(STATE_COLLECTION, STATE_ID, state)
        return result

    return firebase_gw.store.run_atomic(run)


# --- Routes of a booking ----------------------------------------------------------------------------


def _straight(start, end) -> dict[str, Any]:
    km = haversine_km(*start, *end) * 1.35
    return {"points": [list(start), list(end)], "seconds": max(20.0, km / 28 * 3600), "km": round(km, 2), "provider": "straight_line_estimate", "approximate": True}


def _ask_router(start, end) -> dict[str, Any]:
    route = osm_service.compute_route(origin_lat=start[0], origin_lng=start[1], dest_lat=end[0], dest_lng=end[1])
    if route["is_approximate"] or len(route["waypoints"]) < 2:
        return _straight(start, end)
    return {
        "points": [[round(p["lat"], 5), round(p["lng"], 5)] for p in route["waypoints"]],
        "seconds": max(20.0, float(route["duration_seconds"])),
        "km": route["distance_km"],
        "provider": route["provider"],
        "approximate": False,
    }


def _stops(state: dict[str, Any], booking: dict[str, Any]) -> dict[str, tuple]:
    unit = _unit_of(state, booking)
    here, pickup = (unit["lat"], unit["lng"]), (booking["pickup"]["lat"], booking["pickup"]["lng"])
    hospital = (booking["destination"]["lat"], booking["destination"]["lng"])
    return {"to_pickup": (here, pickup), "to_hospital": (pickup, hospital), "to_home": (hospital, tuple(_loops()[unit["loop"]][0].points[0]))}


def _straight_legs(state: dict[str, Any], booking: dict[str, Any]) -> dict[str, Any]:
    return {name: _straight(*ends) for name, ends in _stops(state, booking).items()}


def _set_legs(state: dict[str, Any], booking: dict[str, Any], legs: dict[str, Any], now: float) -> None:
    t = _clock(state, now)
    # A route starts and ends on the nearest road: join the parts, so the vehicle never jumps.
    unit = _unit_of(state, booking)
    end = [unit["lat"], unit["lng"]]
    for name in ("to_pickup", "to_hospital", "to_home"):
        if haversine_km(*end, *legs[name]["points"][0]) > 0.002:
            legs[name]["points"].insert(0, end)
        end = legs[name]["points"][-1]
    legs["to_home"]["points"].append(list(_loops()[unit["loop"]][0].points[0]))
    marks = {"on_the_way": t + PREPARE_SECONDS}
    marks["arrived"] = marks["on_the_way"] + legs["to_pickup"]["seconds"]
    marks["patient_picked_up"] = marks["arrived"] + BOARDING_SECONDS
    marks["reached_hospital"] = marks["patient_picked_up"] + legs["to_hospital"]["seconds"]
    marks["completed"] = marks["reached_hospital"] + HANDOVER_SECONDS
    booking.update({"legs": legs, "marks": marks})


# --- What a viewer sees -----------------------------------------------------------------------------


def _number(n: int) -> str:
    return f"DEMO-KA-{n:02d}"


def _eta(booking: dict[str, Any], t: float, speed: float) -> dict[str, Any]:
    """Time and distance to the next stop. Minutes are simulated time, seconds are how long you wait."""
    if not booking.get("legs") or booking["status"] not in ("accepted", "on_the_way", "patient_picked_up"):
        return {"eta_minutes": 0 if booking.get("legs") else None, "eta_real_seconds": None, "remaining_km": None}
    name, start, end = ("to_hospital", "patient_picked_up", "reached_hospital") if booking["status"] == "patient_picked_up" else ("to_pickup", "on_the_way", "arrived")
    left, marks = max(0.0, booking["marks"][end] - t), booking["marks"]
    share = min(1.0, left / max(1.0, marks[end] - marks[start]))
    return {"eta_minutes": math.ceil(left / 60), "eta_real_seconds": math.ceil(left / speed), "remaining_km": round(booking["legs"][name]["km"] * share, 1)}


def _unit_view(state: dict[str, Any], unit: dict[str, Any], t: float, now: float, viewer_id: str, sees_all: bool) -> dict[str, Any]:
    booking = state["active"].get(unit.get("booking")) if unit["phase"] == "trip" else None
    mine = bool(booking) and booking["patient_user_id"] == viewer_id
    status = (STEPS[booking["status"]][2] or "assigned") if booking else ("returning" if unit["phase"] == "returning" else "available")
    view = {
        "id": f"demo-amb-{unit['n']:02d}",
        "vehicle_number": _number(unit["n"]),
        "ambulance_type": TYPES[unit["n"] % len(TYPES)],
        "driver": {"name": f"{DRIVER_NAMES[unit['n'] - 1]} (demo driver)", "licence": f"DEMO-LICENCE-{unit['n']:02d}", "is_fictional": True},
        "area": _loops()[unit["loop"]][1],
        "status": status,
        "is_available": booking is None,
        "is_mine": mine,
        "is_simulated": True,
        "gps_label": GPS_LABEL,
        "last_update": _iso(now),
    }
    if booking and not (mine or sees_all):
        # The position would show where somebody else asked to be picked up.
        return {**view, "lat": None, "lng": None, "path": [], "position_hidden": True}
    lat, lng, heading, speed = _place(state, unit, t)
    ahead = state["speed"] * STEP_SECONDS if state["status"] == RUNNING else 0
    path = [_place(state, unit, t + i * ahead) for i in range(1, STEPS_AHEAD + 1)] if ahead else []
    view.update(
        {
            "lat": round(lat, 6),
            "lng": round(lng, 6),
            "heading_deg": heading,
            "speed_kmh": round(speed) if state["status"] == RUNNING else 0,
            "path": [[round(p[0], 6), round(p[1], 6), p[2]] for p in path],
        }
    )
    if booking:
        view.update({"booking_id": booking["code"], "destination": booking["destination"]["name"], **_eta(booking, t, state["speed"])})
    return view


def _booking_view(state: Optional[dict[str, Any]], booking: dict[str, Any], now: float) -> dict[str, Any]:
    running = bool(state) and booking["id"] in state["active"]
    view = {
        "id": booking["id"],
        "booking_id": booking["code"],
        "status": booking["status"],
        "status_label": STEPS[booking["status"]][0],
        "is_running": running,
        "demo_only": True,
        "pickup": booking["pickup"],
        "destination": booking["destination"],
        "ambulance": {"id": f"demo-amb-{booking['unit']:02d}", "vehicle_number": _number(booking["unit"]), "driver_name": f"{DRIVER_NAMES[booking['unit'] - 1]} (demo driver)"},
        "assigned_from_km": booking["assigned_from_km"],
        "compared_with": booking["compared_with"],
        "timeline": booking["timeline"],
        "created_at": booking["created_at"],
        "finished_at": booking.get("finished_at"),
        "cancellation_reason": booking.get("cancellation_reason"),
    }
    if running:
        legs = booking.get("legs") or {}
        view.update(_eta(booking, _clock(state, now), state["speed"]))
        view["route_is_approximate"] = any(legs[n]["approximate"] for n in ("to_pickup", "to_hospital")) if legs else None
        view["routes"] = {name: legs[name]["points"] for name in ("to_pickup", "to_hospital")} if legs else None
    return view


def fleet_view(viewer: dict[str, Any], sees_all: bool = False) -> dict[str, Any]:
    def work(state, now):
        t = _clock(state, now)
        view = {
            "is_demo": True,
            "notice": NOTICE,
            "enabled": state["enabled"],
            "status": state["status"],
            "size": state["size"],
            "radius_km": state["radius_km"],
            "speed": state["speed"],
            "step_seconds": STEP_SECONDS,
            "units": [],
            "my_booking": None,
        }
        if not state["enabled"]:
            return view
        view["units"] = [_unit_view(state, u, t, now, viewer["id"], sees_all) for u in state["units"]]
        mine = next((b for b in state["active"].values() if b["patient_user_id"] == viewer["id"]), None)
        view["my_booking"] = _booking_view(state, mine, now) if mine else None
        if sees_all:
            view["active_bookings"] = [_booking_view(state, b, now) for b in state["active"].values()]
        return view

    return _with_state(work, save=False)


# --- Bookings ---------------------------------------------------------------------------------------


def book(patient: dict[str, Any], lat: float, lng: float, label: str = "", destination_id: Optional[str] = None) -> dict[str, Any]:
    """Give the nearest free demo ambulance to a patient and start its drive."""
    if _from_centre(lat, lng) > PICKUP_LIMIT_KM:
        raise FleetError(f"The demo ambulances drive around Sapthagiri NPS University. Choose a pickup point within {PICKUP_LIMIT_KM:g} km of it.", "OUTSIDE_DEMO_AREA", 422)
    hospitals = [d for d in destinations() if destination_id in (None, "", d["id"])]
    if not hospitals:
        raise FleetError("This hospital is not in the list of the demonstration.", "UNKNOWN_DESTINATION", 422)
    hospital = min(hospitals, key=lambda d: haversine_km(lat, lng, d["lat"], d["lng"]))

    def reserve(state, now):
        _require_running(state)
        if any(b["patient_user_id"] == patient["id"] for b in state["active"].values()):
            raise FleetError("You already have a running demonstration. Finish or cancel it first.", "ACTIVE_BOOKING_EXISTS")
        t = _clock(state, now)
        free = [(haversine_km(lat, lng, *place[:2]), u["n"], u, place) for u in state["units"] if u["phase"] != "trip" for place in [_place(state, u, t)]]
        if not free:
            raise FleetError("All demo ambulances are busy. Wait until one is free.", "NO_UNIT_FREE")
        away_km, _, unit, place = min(free, key=lambda f: f[:2])
        booking_id = f"demo-booking-{uuid.uuid4().hex[:12]}"
        booking = {
            "id": booking_id,
            "code": f"DEMO-{uuid.uuid4().hex[:6].upper()}",
            "patient_user_id": patient["id"],
            "unit": unit["n"],
            "status": "requested",
            "pickup": {"lat": lat, "lng": lng, "label": label},
            "destination": dict(hospital),
            "assigned_from_km": away_km,
            "compared_with": len(free),
            "timeline": [],
            "created_at": _iso(now),
            "created_epoch": now,
            "data_classification": "simulated",
        }
        _step(booking, "requested", now)
        _step(booking, "accepted", now, f"{_number(unit['n'])} was the nearest of {len(free)} free demo ambulances, {away_km} km away in a straight line.")
        for key in ("path", "offset", "since"):
            unit.pop(key, None)
        unit.update({"phase": "trip", "booking": booking_id, "lat": place[0], "lng": place[1], "heading": place[2]})
        state["active"][booking_id] = booking
        return booking_id, _stops(state, booking)

    booking_id, stops = _with_state(reserve)
    # The router may need seconds: it is asked after the reservation, without blocking other requests.
    with ThreadPoolExecutor(max_workers=3) as pool:
        answers = {name: pool.submit(_ask_router, *ends) for name, ends in stops.items()}
    legs = {name: answer.result() for name, answer in answers.items()}

    def start(state, now):
        booking = state["active"].get(booking_id)
        if booking is None:  # cancelled or reset in the meantime
            return _booking_view(state, firebase_gw.store.get_doc(BOOKINGS_COLLECTION, booking_id), now)
        if not booking.get("legs"):
            _set_legs(state, booking, legs, now)
        return _booking_view(state, booking, now)

    return _with_state(start)


def cancel(user: dict[str, Any], booking_id: str, reason: str = "", as_admin: bool = False) -> dict[str, Any]:
    def work(state, now):
        booking = state["active"].get(booking_id)
        if booking is None:
            past = firebase_gw.store.get_doc(BOOKINGS_COLLECTION, booking_id)
            if past and (as_admin or past["patient_user_id"] == user["id"]):
                raise FleetError("This demonstration is already finished.", "ALREADY_FINISHED")
            raise FleetError("Demonstration not found.", "NOT_FOUND", 404)
        if not as_admin and booking["patient_user_id"] != user["id"]:
            raise FleetError("Demonstration not found.", "NOT_FOUND", 404)
        booking["cancellation_reason"] = reason or None
        _finish(state, booking, "cancelled", now, _clock(state, now), reason)
        return _booking_view(None, booking, now)

    return _with_state(work)


def bookings(viewer: dict[str, Any], sees_all: bool = False, limit: int = 50) -> list[dict[str, Any]]:
    """Newest first: running ones, then finished ones."""

    def work(state, now):
        rows = list(state["active"].values()) + firebase_gw.store.query(BOOKINGS_COLLECTION)
        rows = [b for b in rows if sees_all or b["patient_user_id"] == viewer["id"]]
        rows.sort(key=lambda b: b["created_at"], reverse=True)
        return [_booking_view(state, b, now) for b in rows[:limit]]

    return _with_state(work, save=False)


# --- Administrator ------------------------------------------------------------------------------------


def _require_running(state: dict[str, Any]) -> None:
    if not state["enabled"]:
        raise FleetError("The ambulance demonstration is switched off by the administrator.", "FLEET_DISABLED")
    if state["status"] != RUNNING:
        raise FleetError("The ambulance demonstration is paused by the administrator.", "FLEET_NOT_RUNNING")


def _cancel_all(state: dict[str, Any], now: float, reason: str) -> int:
    running = list(state["active"].values())
    for booking in running:
        booking["cancellation_reason"] = reason
        _finish(state, booking, "cancelled", now, _clock(state, now), reason)
    return len(running)


def control(action: str) -> dict[str, Any]:
    """start / resume / pause / reset / enable / disable. Returns how many running demos were ended."""

    def work(state, now):
        ended = 0
        if action in ("start", "resume", "pause"):
            if not state["enabled"]:
                raise FleetError("Switch the demonstration on first.", "FLEET_DISABLED")
            state["clock"], state["clock_at"] = _clock(state, now), now
            state["status"] = PAUSED if action == "pause" else RUNNING
        else:
            if action in ("reset", "disable"):
                ended = _cancel_all(state, now, "The administrator reset the demonstration." if action == "reset" else "The administrator switched the demonstration off.")
            kept = {k: state[k] for k in ("enabled", "size", "radius_km", "speed")}
            kept["enabled"] = action != "disable" if action != "reset" else kept["enabled"]
            state.update(_new_state(**kept, status=RUNNING if action == "enable" else STOPPED))
        return ended

    return {"action": action, "ended_bookings": _with_state(work)}


def change_settings(size: Optional[int] = None, radius_km: Optional[float] = None, speed: Optional[int] = None) -> None:
    def work(state, now):
        state["clock"], state["clock_at"] = _clock(state, now), now
        if speed is not None:
            state["speed"] = speed
        if radius_km is not None and radius_km != state["radius_km"]:
            if state["active"]:
                raise FleetError("A demonstration is running. Wait for it or reset the fleet, then change the radius.", "FLEET_BUSY")
            state["radius_km"] = radius_km
            state["units"] = [_home(n, radius_km, state["clock"]) for n in range(1, state["size"] + 1)]
        if size is not None and size != state["size"]:
            if any(u["n"] > size and u["phase"] == "trip" for u in state["units"]):
                raise FleetError("An ambulance that would be removed is on a trip. Wait for it or reset the fleet.", "FLEET_BUSY")
            state["units"] = [u for u in state["units"] if u["n"] <= size]
            state["units"] += [_home(n, state["radius_km"], state["clock"]) for n in range(len(state["units"]) + 1, size + 1)]
            state["size"] = size

    _with_state(work)
