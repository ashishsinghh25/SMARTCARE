"""The SIMULATED ambulance fleet around Sapthagiri NPS University.

Everything here is a demonstration: vehicles, drivers and positions are invented, nothing is sent to a
real ambulance or hospital, and the records live in their own collections (demo_fleet,
demo_fleet_bookings). Real units and bookings are the SQL tables of the ambulance module; the two never mix.

There is no background job. The fleet has a clock, and a position is calculated from that clock when
somebody looks: a vehicle is "n metres along its road since second x". So the simulation costs nothing
while nobody watches, it survives a restart, and it goes on at the right place afterwards.

Patrols follow stored real roads (data/demo_fleet): two ambulances start in each of ten named areas. The way
to the pickup, to the hospital and back is worked out once per booking on the stored roads of the area
(local_roads), so the demonstration needs no service on the internet. Outside of them a road router is asked;
without an answer it is a straight line, marked approximate. On every road a vehicle has a time table (class Road): it brakes for
bends, pulls away again and is faster on straight roads, so speed and arrival time change while it drives.
"""
from __future__ import annotations

import json
import math
import time
import uuid
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Optional

from app.config.settings import settings
from app.db.demo_identity import demo_phone
from app.services import local_roads
from app.services.firebase_service import firebase_gw
from app.services.osm_service import haversine_km, osm_service

DATA = Path(__file__).resolve().parents[2] / "data"
STATE_COLLECTION, STATE_ID = "demo_fleet", "state"
STATE_VERSION = 2  # a stored fleet of an older version is replaced by a new one
BOOKINGS_COLLECTION = "demo_fleet_bookings"

MIN_SIZE, MAX_SIZE, DEFAULT_SIZE = 10, 20, 20
MIN_RADIUS_KM, MAX_RADIUS_KM, DEFAULT_RADIUS_KM = 3.0, 8.0, 8.0
SPEEDS, DEFAULT_SPEED = (1, 2, 5, 10, 20), 5
PICKUP_LIMIT_KM = 12.0  # a pickup further away would have no demo ambulance near it

PREPARE_SECONDS, BOARDING_SECONDS, HANDOVER_SECONDS = 20, 60, 45  # simulated time
ROUTE_WAIT_SECONDS = 40  # real time after which a booking without an answer of the router goes on
STEP_SECONDS, STEPS_AHEAD = 0.5, 10  # positions sent ahead, so the map moves smoothly between two updates
MAX_TEST_BOOKINGS = 5
TEST_PATIENT = "demo-test-patient-"  # owner of the bookings that the operator starts for a demonstration

GPS_LABEL = "DEMO / SIMULATED"
NOTICE = "SIMULATED DEMONSTRATION. These ambulances, drivers and positions are not real and nobody is sent. In an emergency call 112."

RUNNING, PAUSED, STOPPED = "running", "paused", "stopped"
DRIVER_NAMES = (
    "Arjun", "Meera", "Kiran", "Divya", "Suresh", "Lakshmi", "Naveen", "Asha", "Prakash", "Kavya",
    "Ramesh", "Anitha", "Vinod", "Pooja", "Manoj", "Rekha", "Harish", "Nisha", "Ganesh", "Deepa",
)  # fmt: skip
TYPES = ("Basic life support (BLS)", "Advanced life support (ALS)", "Patient transport")
OUT_OF_SERVICE = "out_of_service"

# status of a booking -> (title, note in the timeline, status of its ambulance)
STEPS = {
    "requested": ("Booking confirmed", "A demo booking. Nobody is sent.", None),
    "accepted": ("Ambulance assigned", "Assigned by the simulation. No real driver was contacted.", "assigned"),
    "on_the_way": ("On the way", "Driving to the pickup point.", "to_pickup"),
    "arrived": ("Arrived", "The demo ambulance is at the pickup point.", "at_pickup"),
    "patient_picked_up": ("Driving to the hospital", "", "to_hospital"),
    "reached_hospital": ("Reached the hospital", "Simulated handover. The hospital was not contacted.", "at_hospital"),
    "completed": ("Completed", "The demo ambulance is available again.", None),
    "cancelled": ("Cancelled", "", None),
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
    """A line of points with a time table that needs exactly the given number of seconds.

    loop: the road is driven round and round, so the vehicle does not stop where the line ends."""

    STEP_METRES = 25.0
    ACCELERATION = 1.4  # metres per second, each second

    def __init__(self, points: list, seconds: float, loop: bool = False) -> None:
        self.points, self.seconds = points, max(1.0, float(seconds))
        self.reach, directions = [0.0], []
        for (lat1, lng1), (lat2, lng2) in zip(points, points[1:]):
            dy, dx = (lat2 - lat1) * 110_574, (lng2 - lng1) * 111_320 * math.cos(math.radians(lat1))
            self.reach.append(self.reach[-1] + math.hypot(dx, dy))
            directions.append(math.atan2(dx, dy))
        self.metres = self.reach[-1]
        self._plan(directions, loop)

    def _plan(self, directions: list, loop: bool) -> None:
        """Speeds along the road: slow in bends (and at both ends), changing traffic on the straight parts."""
        steps = max(2, math.ceil(self.metres / self.STEP_METRES))
        gap = self.metres / steps
        cruise = 1.35 * self.metres / self.seconds
        wave = (abs(self.points[0][0]) * 7919 + abs(self.points[0][1]) * 104_729) % math.tau
        pace = [cruise * (0.86 + 0.14 * math.sin(i * gap / 160 + wave)) for i in range(steps + 1)]
        if gap > 0:
            bends = [(self.reach[i], self._turn(directions[i - 1], directions[i])) for i in range(1, len(directions))]
            if loop:
                bends.append((0.0, self._turn(directions[-1], directions[0])))
            for at, turn in bends:
                i = round(at / gap)
                pace[i] = min(pace[i], cruise * (1 - 0.72 * min(1.0, turn / 1.4)))
        pace[0] = pace[-1] = min(pace[0], pace[-1]) if loop else cruise * 0.15
        for i in range(1, steps + 1):  # pull away
            pace[i] = min(pace[i], math.sqrt(pace[i - 1] ** 2 + 2 * self.ACCELERATION * gap))
        for i in range(steps - 1, -1, -1):  # brake in time
            pace[i] = min(pace[i], math.sqrt(pace[i + 1] ** 2 + 2 * self.ACCELERATION * gap))
        times = [0.0]
        for a, b in zip(pace, pace[1:]):
            times.append(times[-1] + (2 * gap / (a + b) if a + b > 0 else 0.0))
        stretch = self.seconds / times[-1] if times[-1] > 0 else 1.0
        self._gap, self._times, self._pace = gap, [t * stretch for t in times], [p / stretch for p in pace]

    @staticmethod
    def _turn(a: float, b: float) -> float:
        """Angle between two directions: 0 = straight on, pi = turning back."""
        return abs((b - a + math.pi) % math.tau - math.pi)

    def _moment(self, second: float) -> tuple[int, float]:
        """(step of the time table, part of it that is done) at this second."""
        second = min(max(second, 0.0), self.seconds)
        i = min(bisect_right(self._times, second), len(self._times) - 1) - 1
        span = self._times[i + 1] - self._times[i]
        return i, min(1.0, (second - self._times[i]) / span) if span else 0.0

    def driven(self, second: float) -> float:
        """Metres after this many seconds."""
        i, k = self._moment(second)
        return min(self.metres, (i + k) * self._gap)

    def speed_kmh(self, second: float) -> float:
        i, k = self._moment(second)
        return (self._pace[i] + (self._pace[i + 1] - self._pace[i]) * k) * 3.6

    def at_second(self, second: float) -> tuple[float, float, int]:
        return self.at(self.driven(second))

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


@lru_cache(maxsize=128)
def _cached_road(points: tuple, seconds: float) -> Road:
    return Road(list(points), seconds)


def _road(leg: dict[str, Any]) -> Road:
    """The road of a trip. It is looked at every two seconds, its time table is made once."""
    return _cached_road(tuple(map(tuple, leg["points"])), leg["seconds"])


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
    """(road, name of the area, largest distance from the university) of every stored patrol.

    First the ten named starting areas (one loop of each, then the second of each), then the other roads."""
    named = _road_file()["area_loops"]
    stored = named[::2] + named[1::2] + _road_file()["loops"]
    return [(Road(l["points"], l["seconds"], loop=True), l["area"], max(_from_centre(*p) for p in l["points"])) for l in stored]


@lru_cache(maxsize=32)
def _spread(radius_km: float) -> tuple[int, ...]:
    """The patrols inside the radius: the named areas, then roads as far as possible from the ones before.

    A bigger fleet therefore keeps the places of the smaller one and only adds vehicles."""
    loops, named = _loops(), len(_road_file()["area_loops"])
    inside = [i for i, (_, _, reach) in enumerate(loops) if reach <= radius_km]
    chosen, free = [i for i in inside if i < named][:MAX_SIZE], [i for i in inside if i >= named]
    if not chosen:
        chosen = [free.pop(0)]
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
        "areas": list(dict.fromkeys(l["area"] for l in _road_file()["area_loops"])),
        "destinations": list(destinations()),
        "pickup_limit_km": PICKUP_LIMIT_KM,
        "size": {"min": MIN_SIZE, "max": MAX_SIZE},
        "radius_km": {"min": MIN_RADIUS_KM, "max": MAX_RADIUS_KM},
        "speeds": list(SPEEDS),
        "max_test_bookings": MAX_TEST_BOOKINGS,
        "attribution": _road_file()["attribution"],
        "notice": NOTICE,
    }


# --- The state: settings, clock, units, running bookings ------------------------------------------


def _home(n: int, radius_km: float, since: float = 0.0) -> dict[str, Any]:
    """Vehicle n at the start of its loop. offset: seconds of the loop that it has already driven."""
    return {"n": n, "loop": _spread(radius_km)[n - 1], "phase": "patrol", "since": since, "offset": 0.0}


def _new_state(**settings_kept: Any) -> dict[str, Any]:
    state = {
        "v": STATE_VERSION,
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


def _leg_now(booking: dict[str, Any], t: float) -> tuple[str, Road, float]:
    """(name, road, second on this road) of the part of a trip that is driven at second t."""
    name, end = ("to_pickup", "arrived") if t < booking["marks"]["patient_picked_up"] else ("to_hospital", "reached_hospital")
    road = _road(booking["legs"][name])
    # Counted back from the arrival, so a step that the operator skipped ends at the right place.
    return name, road, road.seconds - (booking["marks"][end] - t)


def _place(state: dict[str, Any], unit: dict[str, Any], t: float) -> tuple[float, float, int, float]:
    """(lat, lng, heading, speed in km/h) of a unit at second t of the fleet clock."""
    if unit["phase"] == "trip":
        booking = state["active"][unit["booking"]]
        if not booking.get("legs"):  # assigned, waiting for the route: it stands where it was
            return unit["lat"], unit["lng"], unit["heading"], 0.0
        _, road, second = _leg_now(booking, t)
        return (*road.at_second(second), road.speed_kmh(second) if 0 < second < road.seconds else 0.0)
    parked = "parked_at" in unit
    t = unit.get("parked_at", t)  # out of service: the time stands still for this vehicle
    if unit["phase"] == "returning":
        road = _road(unit["path"])
        if t < unit["since"] + road.seconds:
            return (*road.at_second(t - unit["since"]), 0.0 if parked else road.speed_kmh(t - unit["since"]))
        unit = {**unit, "offset": 0.0, "since": unit["since"] + road.seconds}
    road = _loops()[unit["loop"]][0]
    second = (unit["offset"] + t - unit["since"]) % road.seconds
    return (*road.at_second(second), 0.0 if parked else road.speed_kmh(second))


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

    del state["active"][booking["id"]]
    _close(booking, status, at, note)


def _close(booking: dict[str, Any], status: str, at: float, note: str = "") -> None:
    """Put a finished booking into the history."""
    _step(booking, status, at, note)
    booking["finished_at"] = _iso(at)
    for key in ("marks", "legs"):
        booking.pop(key, None)
    # The history needs no exact pickup point: about 1 km is enough.
    booking["pickup"] = {**booking["pickup"], "lat": round(booking["pickup"]["lat"], 2), "lng": round(booking["pickup"]["lng"], 2)}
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
        if unit["phase"] == "returning" and "parked_at" not in unit and unit["since"] + unit["path"]["seconds"] <= t:
            unit.update({"phase": "patrol", "since": unit["since"] + unit["path"]["seconds"], "offset": 0.0})
            del unit["path"]
            changed = True
    return changed


def _with_state(work: Callable[[dict[str, Any], float], Any], save: bool = True) -> Any:
    """Load the state, bring it up to date, work with it and save it. One caller at a time."""

    def run(store):
        now = _now()
        state = store.get_doc(STATE_COLLECTION, STATE_ID)
        changed = state is None or state.get("v") != STATE_VERSION
        if changed:
            state = _replace_old(state, now) if state else _new_state()
        changed = _advance(state, now) or changed
        result = work(state, now)
        if save or changed:
            store.set_doc(STATE_COLLECTION, STATE_ID, state)
        return result

    return firebase_gw.store.run_atomic(run)


def _replace_old(state: dict[str, Any], now: float) -> dict[str, Any]:
    """A fleet stored by an older version: its running demonstrations end, its switch and its speed stay."""
    for booking in state["active"].values():
        booking["cancellation_reason"] = "The demonstration was updated."
        _close(booking, "cancelled", now, booking["cancellation_reason"])
    return _new_state(enabled=state["enabled"], speed=state["speed"])


# --- Routes of a booking ----------------------------------------------------------------------------


def _straight(start, end) -> dict[str, Any]:
    km = haversine_km(*start, *end) * 1.35
    return {"points": [list(start), list(end)], "seconds": max(20.0, km / 28 * 3600), "km": round(km, 2), "provider": "straight_line_estimate", "approximate": True}


def _ask_router(start, end) -> dict[str, Any]:
    stored = local_roads.route(start, end)
    if stored and len(stored["points"]) > 1:
        points = [[round(lat, 5), round(lng, 5)] for lat, lng in stored["points"]]
        return {"points": points, "seconds": max(20.0, stored["seconds"]), "km": round(stored["metres"] / 1000, 2), "provider": "local_roads", "approximate": False}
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


def _minutes_to(places: list[tuple[float, float]], point: tuple[float, float]) -> list[dict[str, Any]]:
    """Road distance and driving time from every place to one point, worked out for all at once."""
    table, rows = local_roads.times(places, point) or osm_service.travel_table(places, point), []
    for i, place in enumerate(places):
        found = table[i] if table else None
        leg = {"km": found["metres"] / 1000, "seconds": found["seconds"]} if found else _straight(place, point)
        rows.append({"distance_km": round(leg["km"], 1), "eta_minutes": math.ceil((PREPARE_SECONDS + leg["seconds"]) / 60), "is_estimate": not found})
    return rows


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


def _unit_id(n: int) -> str:
    return f"AMB{n:03d}"


def _vehicle(n: int) -> dict[str, Any]:
    """The invented vehicle and driver. The telephone number starts with zeros, so nobody can be called."""
    return {
        "id": _unit_id(n),
        "vehicle_number": f"DEMO-KA-{n:02d}",
        "ambulance_type": TYPES[n % len(TYPES)],
        "driver": {"name": f"{DRIVER_NAMES[n - 1]} (demo driver)", "phone": demo_phone(f"97{n:03d}"), "licence": f"DEMO-LICENCE-{n:02d}", "is_fictional": True},
    }


def _find_unit(state: dict[str, Any], unit_id: str) -> dict[str, Any]:
    unit = next((u for u in state["units"] if _unit_id(u["n"]) == unit_id), None)
    if unit is None:
        raise FleetError("This ambulance is not part of the demonstration.", "UNKNOWN_AMBULANCE", 404)
    return unit


def _is_free(unit: dict[str, Any]) -> bool:
    return unit["phase"] != "trip" and "parked_at" not in unit


def _eta(booking: dict[str, Any], t: float, speed: float) -> dict[str, Any]:
    """Time and distance to the next stop. Minutes are simulated time, seconds are how long you wait."""
    if not booking.get("legs") or booking["status"] not in ("accepted", "on_the_way", "patient_picked_up"):
        return {"eta_minutes": 0 if booking.get("legs") else None, "eta_real_seconds": None, "remaining_km": None}
    name, road, second = _leg_now(booking, t)
    left = max(0.0, booking["marks"]["arrived" if name == "to_pickup" else "reached_hospital"] - t)
    share = 1 - road.driven(second) / road.metres if road.metres else 0.0
    return {"eta_minutes": math.ceil(left / 60), "eta_real_seconds": math.ceil(left / speed), "remaining_km": round(booking["legs"][name]["km"] * share, 1)}


def _unit_view(state: dict[str, Any], unit: dict[str, Any], t: float, now: float, viewer_id: str, sees_all: bool) -> dict[str, Any]:
    booking = state["active"].get(unit.get("booking")) if unit["phase"] == "trip" else None
    mine = bool(booking) and booking["patient_user_id"] == viewer_id
    if booking:
        status = STEPS[booking["status"]][2] or "assigned"
    elif "parked_at" in unit:
        status = OUT_OF_SERVICE
    else:
        status = "returning" if unit["phase"] == "returning" else "available"
    view = {
        **_vehicle(unit["n"]),
        "area": _loops()[unit["loop"]][1],
        "status": status,
        "is_available": _is_free(unit),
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
        "ambulance": _vehicle(booking["unit"]),
        "chosen_by_patient": bool(booking.get("chosen")),
        "is_test": booking["patient_user_id"].startswith(TEST_PATIENT),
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


def _view_for(state: dict[str, Any], now: float, viewer: dict[str, Any], sees_all: bool) -> dict[str, Any]:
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


def fleet_view(viewer: dict[str, Any], sees_all: bool = False) -> dict[str, Any]:
    return _with_state(lambda state, now: _view_for(state, now, viewer, sees_all), save=False)


def fleet_views(viewers: dict[str, tuple[dict[str, Any], bool]]) -> dict[str, dict[str, Any]]:
    """The same for many viewers at one moment, with one look into the database (live connection)."""
    return _with_state(lambda state, now: {key: _view_for(state, now, *viewer) for key, viewer in viewers.items()}, save=False)


PUBLIC_UNIT_FIELDS = (
    "id", "vehicle_number", "ambulance_type", "area", "status", "is_available", "is_mine", "is_simulated", "gps_label",
    "lat", "lng", "heading_deg", "speed_kmh", "path", "position_hidden", "last_update",
)  # fmt: skip


def public_view() -> dict[str, Any]:
    """For the home page: the moving fleet without drivers, bookings and the places of running trips."""
    view = fleet_view({"id": ""})
    view.pop("my_booking")
    view["units"] = [{k: u[k] for k in PUBLIC_UNIT_FIELDS if k in u} for u in view["units"]]
    view["reference"] = options()["reference"]
    return view


def patrol_route(unit_id: str) -> dict[str, Any]:
    """The road a free ambulance drives now. Trips are private: their viewers get the route with the booking."""

    def work(state, now):
        unit = _find_unit(state, unit_id)
        if not state["enabled"] or unit["phase"] == "trip":
            return {"id": unit_id, "points": [], "on_trip": unit["phase"] == "trip", "is_approximate": False}
        returning = unit["phase"] == "returning"
        points = unit["path"]["points"] if returning else _loops()[unit["loop"]][0].points
        return {"id": unit_id, "points": points, "on_trip": False, "is_approximate": returning and unit["path"]["approximate"]}

    return _with_state(work, save=False)


# --- Bookings ---------------------------------------------------------------------------------------


def _require_area(lat: float, lng: float) -> None:
    away = _from_centre(lat, lng)
    if away > PICKUP_LIMIT_KM:
        raise FleetError(f"This place is {away:,.0f} km from Sapthagiri NPS University, where the demo ambulances drive. Choose a pickup point within {PICKUP_LIMIT_KM:g} km of it.", "OUTSIDE_DEMO_AREA", 422)


def nearby(lat: float, lng: float) -> list[dict[str, Any]]:
    """The free ambulances with road distance and arrival time at this point, the soonest first."""
    _require_area(lat, lng)

    def work(state, now):
        _require_running(state)
        t = _clock(state, now)
        return [({**_vehicle(u["n"]), "area": _loops()[u["loop"]][1]}, _place(state, u, t)[:2]) for u in state["units"] if _is_free(u)]

    free = _with_state(work, save=False)
    rows = [{**unit, **way} for (unit, _), way in zip(free, _minutes_to([place for _, place in free], (lat, lng)))]
    return sorted(rows, key=lambda r: (r["eta_minutes"], r["distance_km"], r["id"]))


def book(patient: dict[str, Any], lat: float, lng: float, label: str = "", destination_id: Optional[str] = None, ambulance_id: Optional[str] = None) -> dict[str, Any]:
    """Give the chosen (or else the nearest) free demo ambulance to a patient and start its drive."""
    _require_area(lat, lng)
    hospitals = [d for d in destinations() if destination_id in (None, "", d["id"])]
    if not hospitals:
        raise FleetError("This hospital is not in the list of the demonstration.", "UNKNOWN_DESTINATION", 422)
    hospital = min(hospitals, key=lambda d: haversine_km(lat, lng, d["lat"], d["lng"]))

    def reserve(state, now):
        _require_running(state)
        if any(b["patient_user_id"] == patient["id"] for b in state["active"].values()):
            raise FleetError("You already have a running demonstration. Finish or cancel it first.", "ACTIVE_BOOKING_EXISTS")
        t = _clock(state, now)
        free = [(haversine_km(lat, lng, *place[:2]), u["n"], u, place) for u in state["units"] if _is_free(u) for place in [_place(state, u, t)]]
        if not free:
            raise FleetError("All demo ambulances are busy. Wait until one is free.", "NO_UNIT_FREE")
        wanted = [f for f in free if f[1] == _find_unit(state, ambulance_id)["n"]] if ambulance_id else free
        if not wanted:
            raise FleetError(f"{ambulance_id} is no longer available. Choose another ambulance.", "AMBULANCE_NOT_AVAILABLE")
        away_km, _, unit, place = min(wanted, key=lambda f: f[:2])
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
            "chosen": bool(ambulance_id),
            "timeline": [],
            "created_at": _iso(now),
            "created_epoch": now,
            "data_classification": "simulated",
        }
        _step(booking, "requested", now)
        why = "was chosen by the patient" if ambulance_id else f"was the nearest of {len(free)} free demo ambulances"
        _step(booking, "accepted", now, f"{_unit_id(unit['n'])} {why}, {away_km} km away in a straight line.")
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


def start_test_bookings(count: int) -> list[dict[str, Any]]:
    """Several invented patients at different places, to show many trips at the same time."""
    places, hospitals, made = _road_file()["places"], destinations(), []
    for i in range(count):
        place = places[i % len(places)]
        patient = {"id": f"{TEST_PATIENT}{uuid.uuid4().hex[:8]}"}
        made.append(book(patient, place["lat"], place["lng"], f"{place['name']} (test booking)", hospitals[(i * 5 + 2) % len(hospitals)]["id"]))
    return made


def bookings(viewer: dict[str, Any], sees_all: bool = False, limit: int = 50) -> list[dict[str, Any]]:
    """Newest first: running ones, then finished ones."""

    def work(state, now):
        rows = list(state["active"].values()) + firebase_gw.store.query(BOOKINGS_COLLECTION)
        rows = [b for b in rows if sees_all or b["patient_user_id"] == viewer["id"]]
        rows.sort(key=lambda b: b["created_at"], reverse=True)
        return [_booking_view(state, b, now) for b in rows[:limit]]

    return _with_state(work, save=False)


def trip_totals() -> dict[str, int]:
    """How many demonstrations were completed or cancelled so far, for the operations dashboard."""
    states = [b["status"] for b in firebase_gw.store.query(BOOKINGS_COLLECTION)]
    return {status: states.count(status) for status in ("completed", "cancelled")}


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


def set_unit_status(unit_id: str, status: str) -> None:
    """Take a free ambulance out of service, or put it back. It goes on where it stopped."""

    def work(state, now):
        unit, t = _find_unit(state, unit_id), _clock(state, now)
        if unit["phase"] == "trip":
            raise FleetError(f"{unit_id} is on a trip. Move the trip to its next step or end it first.", "FLEET_BUSY")
        if status == OUT_OF_SERVICE:
            unit.setdefault("parked_at", t)
        elif "parked_at" in unit:
            unit["since"] += t - unit.pop("parked_at")

    _with_state(work)


def next_step(booking_id: str) -> dict[str, Any]:
    """Move a running trip to its next step at once, without waiting for the drive."""

    def work(state, now):
        booking = state["active"].get(booking_id)
        if booking is None:
            raise FleetError("This demonstration is not running.", "NOT_FOUND", 404)
        _require_running(state)
        if not booking.get("legs"):
            raise FleetError("The road for this trip is still being looked up. Try again in a moment.", "ROUTE_PENDING")
        t, marks = _clock(state, now), booking["marks"]
        coming = [s for s in DRIVING_STEPS if marks[s] > t]
        skipped = marks[coming[0]] - t
        for step in coming:
            marks[step] -= skipped
        _advance(state, now)
        return _booking_view(state, booking, now)

    return _with_state(work)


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
