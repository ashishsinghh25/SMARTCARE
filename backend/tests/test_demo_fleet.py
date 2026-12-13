"""The SIMULATED ambulance fleet around Sapthagiri NPS University."""
import math
import time

import pytest

from app.config.settings import settings
from app.db.models import AmbulanceBooking, AmbulanceUnit
from app.db.session import get_db_session
from app.services import demo_fleet_service as fleet
from app.services.demo_fleet_live import broadcaster
from app.services.firebase_service import firebase_gw
from app.services.osm_service import haversine_km, osm_service
from app.services.user_service import create_user
from app.utils.security import hash_password
from tests.conftest import TEST_PASSWORD, TEST_SUPER_ADMIN_EMAIL

UNIVERSITY = {"lat": 13.0674701, "lng": 77.5043645}
NEAR = {"lat": 13.0605, "lng": 77.5101, "label": "Test pickup"}


class Clock:
    """The tests move the time by hand instead of waiting."""

    def __init__(self):
        self.now = 1_800_000_000.0

    def __call__(self):
        return self.now

    def pass_by(self, simulated_seconds):
        self.now += simulated_seconds / firebase_gw.store.get_doc("demo_fleet", "state")["speed"]


@pytest.fixture
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(fleet, "_now", clock)
    return clock


@pytest.fixture
def api(client, clock):
    """Calls as patient 1, patient 2, the administrator or another demo role, on a fresh fleet."""
    firebase_gw.store.delete_doc("demo_fleet", "state")
    for row in firebase_gw.store.query(fleet.BOOKINGS_COLLECTION):
        firebase_gw.store.delete_doc(fleet.BOOKINGS_COLLECTION, row["id"])
    emails = {"one": "demo.patient@example.org", "admin": TEST_SUPER_ADMIN_EMAIL, "doctor": "demo.doctor@example.org", "driver": "demo.driver@example.org", "operator": "demo.fleet@example.org"}
    for n in range(2, 13):
        email = f"fleet.patient{n}@example.org"
        emails[f"p{n}"] = email
        if firebase_gw.store.get_doc("_test", email) is None:
            create_user(user_id=f"user-fleet-{n}", email=email, phone=None, password_hash=hash_password(TEST_PASSWORD), full_name=f"Fleet Patient {n}", role="patient", verification_status="verified", is_verified=True, approved_roles=["patient"])
            firebase_gw.store.set_doc("_test", email, {"made": True})
    tokens = {}

    def call(who, method, path="", **body):
        if who not in tokens:
            tokens[who] = client.post("/api/auth/login", json={"identifier": emails[who], "password": TEST_PASSWORD}).get_json()["access_token"]
        answer = client.open(f"/api/demo-fleet{path}", method=method, json=body or None, headers={"Authorization": f"Bearer {tokens[who]}"})
        return answer.status_code, answer.get_json()

    call.tokens = tokens
    return call


def positions(view):
    return {u["id"]: (u["lat"], u["lng"]) for u in view["units"]}


@pytest.mark.parametrize("size", [10, 15, 20])
def test_every_fleet_size_is_spread_around_the_university_and_moves(api, clock, size):
    status, answer = api("admin", "PATCH", "/settings", size=size)
    assert status == 200
    before = answer["fleet"]
    assert before["size"] == len(before["units"]) == size
    assert len({u["id"] for u in before["units"]}) == len({u["vehicle_number"] for u in before["units"]}) == len({u["driver"]["name"] for u in before["units"]}) == size
    places = list(positions(before).values())
    assert len(set(places)) == size
    closest = min(haversine_km(*a, *b) for i, a in enumerate(places) for b in places[i + 1 :])
    assert closest > 0.1  # nobody stands on top of somebody else
    for u in before["units"]:
        assert haversine_km(UNIVERSITY["lat"], UNIVERSITY["lng"], u["lat"], u["lng"]) <= before["radius_km"] + 0.1
        assert u["is_simulated"] and u["gps_label"] == "DEMO / SIMULATED" and u["is_available"]
        assert u["vehicle_number"].startswith("DEMO-") and u["driver"]["is_fictional"] and "demo driver" in u["driver"]["name"]
        assert u["last_update"] and u["area"]

    clock.pass_by(30)
    after = api("admin", "GET")[1]
    moved = [haversine_km(*positions(before)[i], *positions(after)[i]) for i in positions(before)]
    assert all(m > 0.02 for m in moved)  # all at the same time
    assert all(m < 0.9 for m in moved)  # and nobody jumps


def test_the_default_is_20_and_the_radius_can_be_changed(api):
    view = api("one", "GET")[1]
    assert view["enabled"] and view["status"] == "running" and len(view["units"]) == 20 and view["is_demo"]
    for radius in (3, 8):
        units = api("admin", "PATCH", "/settings", radius_km=radius)[1]["fleet"]["units"]
        far = [haversine_km(UNIVERSITY["lat"], UNIVERSITY["lng"], u["lat"], u["lng"]) for u in units]
        assert max(far) <= radius + 0.1
        assert len(units) == 20
    assert max(far) > 4  # radius 8 really uses the larger area


AREAS = ["Sapthagiri NPS University", "Hesaraghatta Road", "Chikkabanavara", "Bagalagunte", "T. Dasarahalli", "Peenya", "Jalahalli", "Nagasandra", "Achit Nagar", "Soladevanahalli"]


def test_twenty_ambulances_start_in_the_ten_named_areas_with_complete_details(api):
    units = api("one", "GET")[1]["units"]
    assert [u["id"] for u in units] == [f"AMB{n:03d}" for n in range(1, 21)]
    assert [u["area"] for u in units] == AREAS * 2 == api("one", "GET", "/options")[1]["areas"] * 2
    sources = {l["area"]: l["source"] for l in fleet._road_file()["area_loops"]}
    assert set(sources) == set(AREAS) and all(s.startswith("https://www.openstreetmap.org/") for s in sources.values())
    for u in units:
        assert "DEMO" in u["vehicle_number"] and u["ambulance_type"] in fleet.TYPES
        assert u["driver"]["phone"].startswith("+91-00000-")  # no telephone number of India starts with zeros
        assert 12.97 < u["lat"] < 13.17 and 77.40 < u["lng"] < 77.61
    assert len({u["driver"]["phone"] for u in units}) == 20


def metres_from(line, lat, lng):
    """Distance of a point from a line on the map."""
    best = math.inf
    for (a1, o1), (a2, o2) in zip(line, line[1:]):
        kx, ky = 111_320 * math.cos(math.radians(lat)), 110_574
        ax, ay, bx, by = (o1 - lng) * kx, (a1 - lat) * ky, (o2 - lng) * kx, (a2 - lat) * ky
        dx, dy = bx - ax, by - ay
        k = min(1.0, max(0.0, -(ax * dx + ay * dy) / (dx * dx + dy * dy))) if dx or dy else 0.0
        best = min(best, math.hypot(ax + k * dx, ay + k * dy))
    return best


def test_every_ambulance_follows_its_own_road_with_changing_speed(api, clock, client):
    ids = [u["id"] for u in api("one", "GET")[1]["units"]]
    roads = {i: client.get(f"/api/demo-fleet/units/{i}/route").get_json()["points"] for i in ids}
    assert len({str(r) for r in roads.values()}) == 20 and all(len(r) > 10 for r in roads.values())
    speeds = {i: set() for i in ids}
    for _ in range(40):
        clock.now += 2
        for u in api("one", "GET")[1]["units"]:
            assert metres_from(roads[u["id"]], u["lat"], u["lng"]) < 3
            assert 0 < u["speed_kmh"] < 80
            speeds[u["id"]].add(u["speed_kmh"])
    assert all(max(s) - min(s) >= 8 for s in speeds.values())


def test_the_positions_sent_ahead_are_the_ones_reached_later(api, clock):
    view = api("one", "GET")[1]
    ahead = {u["id"]: u["path"][3] for u in view["units"]}
    clock.now += 4 * view["step_seconds"]
    for unit in api("one", "GET")[1]["units"]:
        assert haversine_km(*ahead[unit["id"]][:2], unit["lat"], unit["lng"]) < 0.005


def test_a_whole_demonstration(api, clock, monkeypatch):
    view = api("one", "GET")[1]
    nearest = min(view["units"], key=lambda u: haversine_km(NEAR["lat"], NEAR["lng"], u["lat"], u["lng"]))
    status, answer = api("one", "POST", "/bookings", **NEAR)
    assert status == 201
    booking = answer["booking"]
    assert booking["ambulance"]["id"] == nearest["id"] and booking["compared_with"] == 20 and not booking["chosen_by_patient"]
    assert booking["ambulance"]["driver"]["phone"].startswith("+91-00000-") and booking["ambulance"]["ambulance_type"]
    assert [s["label"] for s in booking["timeline"]] == ["Booking confirmed", "Ambulance assigned"]
    assert booking["demo_only"] and booking["status"] == "accepted" and "112" in answer["notice"]
    assert booking["route_is_approximate"] is True  # no road router in the tests: it must say so
    assert booking["eta_minutes"] >= 1

    def look():
        seen = api("one", "GET")[1]
        return seen["my_booking"], next(u for u in seen["units"] if u["id"] == nearest["id"])

    mine, unit = look()
    assert unit["is_mine"] and not unit["is_available"] and unit["status"] == "assigned" and unit["booking_id"] == mine["booking_id"]
    assert unit["destination"] == mine["destination"]["name"]
    start = haversine_km(unit["lat"], unit["lng"], NEAR["lat"], NEAR["lng"])

    clock.pass_by(fleet.PREPARE_SECONDS + 5)
    mine, unit = look()
    assert mine["status"] == "on_the_way" and unit["status"] == "to_pickup" and unit["speed_kmh"] > 0
    first_eta = mine["eta_minutes"]
    seen, last = [mine["status"]], (unit["lat"], unit["lng"])
    for _ in range(400):
        clock.pass_by(15)
        mine, unit = look()
        assert haversine_km(*last, unit["lat"], unit["lng"]) < 0.5  # no jumps, also after the end
        last = (unit["lat"], unit["lng"])
        if mine is None:
            break
        if mine["status"] == "on_the_way":
            assert haversine_km(*last, NEAR["lat"], NEAR["lng"]) <= start + 0.05 and mine["eta_minutes"] <= first_eta
        if mine["status"] == "arrived":
            assert haversine_km(*last, NEAR["lat"], NEAR["lng"]) < 0.05 and unit["status"] == "at_pickup"
        if mine["status"] != seen[-1]:
            seen.append(mine["status"])
    assert seen == ["on_the_way", "arrived", "patient_picked_up", "reached_hospital"]
    assert mine is None and unit["is_available"] and unit["status"] in ("returning", "available")

    past = api("one", "GET", "/bookings")[1]["bookings"][0]
    assert past["status"] == "completed" and past["finished_at"] and not past["is_running"]
    assert [s["status"] for s in past["timeline"]] == ["requested", "accepted", "on_the_way", "arrived", "patient_picked_up", "reached_hospital", "completed"]
    times = [s["timestamp"] for s in past["timeline"]]
    assert times == sorted(times)
    assert past["pickup"]["lat"] == round(NEAR["lat"], 2)  # the history keeps no exact place
    # It drives back and patrols its own roads again.
    for _ in range(300):
        clock.pass_by(30)
        unit = look()[1]
        assert haversine_km(*last, unit["lat"], unit["lng"]) < 0.9
        last = (unit["lat"], unit["lng"])
        if unit["status"] == "available":
            break
    assert unit["status"] == "available"


def test_it_goes_on_correctly_after_hours_without_a_viewer(api, clock):
    api("one", "POST", "/bookings", **NEAR)
    clock.now += 5 * 3600
    view = api("one", "GET")[1]
    assert view["my_booking"] is None and all(u["status"] == "available" for u in view["units"])
    assert api("one", "GET", "/bookings")[1]["bookings"][0]["status"] == "completed"


def test_many_bookings_never_share_an_ambulance(api):
    given = []
    for n in range(2, 12):
        status, answer = api(f"p{n}", "POST", "/bookings", **NEAR)
        assert status == 201
        given.append(answer["booking"]["ambulance"]["id"])
    assert len(set(given)) == 10
    view = api("admin", "GET")[1]
    assert sum(not u["is_available"] for u in view["units"]) == 10 == len(view["active_bookings"])
    assert sorted(b["compared_with"] for b in view["active_bookings"]) == list(range(11, 21))


def test_one_running_demonstration_per_patient_and_a_clear_answer_when_all_are_busy(api):
    api("admin", "PATCH", "/settings", size=10)
    assert api("one", "POST", "/bookings", **NEAR)[0] == 201
    status, answer = api("one", "POST", "/bookings", **NEAR)
    assert status == 409 and answer["error_code"] == "ACTIVE_BOOKING_EXISTS"
    for n in range(2, 11):
        assert api(f"p{n}", "POST", "/bookings", **NEAR)[0] == 201
    status, answer = api("p11", "POST", "/bookings", **NEAR)
    assert status == 409 and answer["error_code"] == "NO_UNIT_FREE"


def test_simultaneous_requests_get_different_ambulances(app, api):
    from concurrent.futures import ThreadPoolExecutor

    from app.services.user_service import get_user

    api("one", "GET")
    patients = [get_user(f"user-fleet-{n}") for n in range(2, 10)]
    with ThreadPoolExecutor(8) as pool:
        booked = list(pool.map(lambda p: fleet.book(p, NEAR["lat"], NEAR["lng"]), patients))
    assert len({b["ambulance"]["id"] for b in booked}) == 8
    # The same patient clicking several times gets one ambulance.
    same = get_user("user-fleet-12")

    def click(_):
        try:
            return fleet.book(same, NEAR["lat"], NEAR["lng"])["id"]
        except fleet.FleetError as err:
            return err.code

    with ThreadPoolExecutor(5) as pool:
        answers = list(pool.map(click, range(5)))
    assert sorted(answers)[:4] == ["ACTIVE_BOOKING_EXISTS"] * 4


def test_cancelling_frees_the_ambulance(api, clock):
    booking = api("one", "POST", "/bookings", **NEAR)[1]["booking"]
    clock.pass_by(60)
    assert api("p2", "POST", f"/bookings/{booking['id']}/cancel", reason="not mine")[0] == 404
    status, answer = api("one", "POST", f"/bookings/{booking['id']}/cancel", reason="Only a test")
    assert status == 200 and answer["booking"]["status"] == "cancelled"
    unit = next(u for u in api("one", "GET")[1]["units"] if u["id"] == booking["ambulance"]["id"])
    assert unit["is_available"]
    status, answer = api("one", "POST", f"/bookings/{booking['id']}/cancel", reason="Again")
    assert status == 409 and answer["error_code"] == "ALREADY_FINISHED"
    assert api("one", "POST", "/bookings", **NEAR)[0] == 201  # and a new one is possible


def test_start_pause_resume_and_reset(api, clock):
    api("one", "POST", "/bookings", **NEAR)
    clock.pass_by(40)
    paused = api("admin", "POST", "/control", action="pause")[1]["fleet"]
    clock.now += 600
    still = api("admin", "GET")[1]
    assert still["status"] == "paused" and positions(still) == positions(paused) and all(u["path"] == [] for u in still["units"])
    status, answer = api("p2", "POST", "/bookings", **NEAR)
    assert status == 409 and answer["error_code"] == "FLEET_NOT_RUNNING"
    resumed = api("admin", "POST", "/control", action="resume")[1]["fleet"]
    assert positions(resumed) == positions(paused)  # it goes on where it stopped
    clock.pass_by(30)
    assert positions(api("admin", "GET")[1]) != positions(paused)

    reset = api("admin", "POST", "/control", action="reset")[1]
    assert reset["ended_bookings"] == 1 and reset["fleet"]["status"] == "stopped"
    assert all(u["is_available"] for u in reset["fleet"]["units"]) and reset["fleet"]["active_bookings"] == []
    assert api("one", "GET")[1]["my_booking"] is None
    past = api("one", "GET", "/bookings")[1]["bookings"][0]
    assert past["status"] == "cancelled" and "reset" in past["cancellation_reason"]
    first = positions(reset["fleet"])
    clock.now += 60
    assert positions(api("admin", "GET")[1]) == first
    assert api("admin", "POST", "/control", action="start")[1]["fleet"]["status"] == "running"
    clock.pass_by(30)
    assert positions(api("admin", "GET")[1]) != first


def test_speed_changes_without_a_jump(api, clock):
    clock.now += 100
    before = positions(api("admin", "GET")[1])
    for speed in (1, 20, 5):
        after = positions(api("admin", "PATCH", "/settings", speed=speed)[1]["fleet"])
        assert after == before
    api("admin", "PATCH", "/settings", speed=1)
    slow = {u["id"]: u for u in api("admin", "GET")[1]["units"]}
    clock.now += 10
    at_1 = positions(api("admin", "GET")[1])
    assert all(haversine_km(slow[i]["lat"], slow[i]["lng"], *at_1[i]) < 0.25 for i in at_1)


def test_switching_off(api):
    api("one", "POST", "/bookings", **NEAR)
    assert api("admin", "POST", "/control", action="disable")[1]["ended_bookings"] == 1
    view = api("one", "GET")[1]
    assert view["enabled"] is False and view["units"] == []
    status, answer = api("one", "POST", "/bookings", **NEAR)
    assert status == 409 and answer["error_code"] == "FLEET_DISABLED"
    assert api("admin", "POST", "/control", action="start")[0] == 409
    view = api("admin", "POST", "/control", action="enable")[1]["fleet"]
    assert view["enabled"] and view["status"] == "running" and len(view["units"]) == 20


def test_changes_that_would_break_a_running_trip_are_refused(api):
    api("admin", "PATCH", "/settings", size=20)
    far = api("admin", "GET")[1]["units"][18]
    assert api("one", "POST", "/bookings", lat=far["lat"], lng=far["lng"])[1]["booking"]["ambulance"]["id"] == far["id"]
    for change in ({"size": 10}, {"radius_km": 3}):
        status, answer = api("admin", "PATCH", "/settings", **change)
        assert status == 409 and answer["error_code"] == "FLEET_BUSY"
    view = api("admin", "GET")[1]
    assert view["size"] == 20 and view["radius_km"] == 8


OPERATOR_PATHS = (("POST", "/control"), ("PATCH", "/settings"), ("PATCH", "/units/AMB001"), ("POST", "/bookings/any/next-step"), ("POST", "/test-bookings"))


def test_only_the_operator_controls_the_fleet(api, client):
    for who in ("one", "doctor", "driver"):
        for method, path in OPERATOR_PATHS:
            assert api(who, method, path)[0] == 403
    for who in ("doctor", "admin", "operator"):
        assert api(who, "POST", "/bookings", **NEAR)[0] == 403
    for method, path in (("GET", ""), ("GET", "/options"), ("GET", "/bookings"), ("POST", "/bookings"), ("POST", "/nearby"), *OPERATOR_PATHS):
        assert client.open(f"/api/demo-fleet{path}", method=method, json={}).status_code == 401
    logged = [a["action"] for a in firebase_gw.store.query("audit_logs")]
    api("admin", "POST", "/control", action="pause")
    assert [a["action"] for a in firebase_gw.store.query("audit_logs")].count("DEMO_FLEET_CONTROL") == logged.count("DEMO_FLEET_CONTROL") + 1


def test_other_patients_do_not_see_where_somebody_is_picked_up(api):
    booking = api("one", "POST", "/bookings", **NEAR)[1]["booking"]
    other = api("p2", "GET")[1]
    unit = next(u for u in other["units"] if u["id"] == booking["ambulance"]["id"])
    assert unit["position_hidden"] and unit["lat"] is None and unit["path"] == [] and "booking_id" not in unit
    assert other["my_booking"] is None and "active_bookings" not in other
    assert str(NEAR["lat"]) not in str(other)
    assert api("p2", "GET", "/bookings")[1]["bookings"] == []
    assert api("admin", "GET")[1]["active_bookings"][0]["pickup"]["lat"] == NEAR["lat"]


@pytest.mark.parametrize(
    "body",
    [{}, {"lat": "x", "lng": 77.5}, {"lat": 13.06}, {"lat": True, "lng": 77.5}, {"lat": float("nan"), "lng": 77.5}, {"lat": 95, "lng": 77.5}, {"lat": 19.07, "lng": 72.87},
     {**NEAR, "label": "x" * 121}, {**NEAR, "label": 5}, {**NEAR, "destination_id": "no-such"}, {**NEAR, "destination_id": 4}],
)  # fmt: skip
def test_wrong_bookings_are_refused(api, body):
    status, answer = api("one", "POST", "/bookings", **body)
    assert status == 422 and answer["error"] and answer["error_code"]


@pytest.mark.parametrize("body", [{}, {"size": 9}, {"size": 21}, {"size": 12.5}, {"size": "many"}, {"radius_km": 2}, {"radius_km": 9}, {"speed": 3}, {"speed": 0}, {"speed": None}])
def test_wrong_settings_are_refused(api, body):
    assert api("admin", "PATCH", "/settings", **body)[0] == 422
    assert api("admin", "POST", "/control", action="explode")[0] == 422


def test_a_chosen_hospital_is_used_and_all_are_real_listed_places(api):
    answer = api("one", "GET", "/options")[1]
    assert len(answer["destinations"]) >= 10 and answer["reference"]["lat"] == UNIVERSITY["lat"] and answer["reference"]["source"].startswith("https://www.openstreetmap.org/")
    assert answer["places"][0]["name"] == "Sapthagiri NPS University" and len(answer["places"]) >= 3
    assert all(haversine_km(UNIVERSITY["lat"], UNIVERSITY["lng"], p["lat"], p["lng"]) <= 8 for p in answer["places"])
    wanted = answer["destinations"][3]
    assert api("one", "POST", "/bookings", **NEAR, destination_id=wanted["id"])[1]["booking"]["destination"] == wanted


def test_real_roads_are_used_when_the_router_answers(api, clock, monkeypatch):
    def router(*, origin_lat, origin_lng, dest_lat, dest_lng, **_):
        corner = {"lat": origin_lat, "lng": dest_lng}
        return {"waypoints": [{"lat": origin_lat + 0.0001, "lng": origin_lng}, corner, {"lat": dest_lat, "lng": dest_lng}], "distance_km": 3.0, "duration_seconds": 300, "provider": "osrm", "is_approximate": False}

    monkeypatch.setattr(osm_service, "compute_route", router)
    booking = api("one", "POST", "/bookings", **NEAR)[1]["booking"]
    assert booking["route_is_approximate"] is False and len(booking["routes"]["to_pickup"]) == 4
    clock.pass_by(fleet.PREPARE_SECONDS + 150)
    mine = api("one", "GET")[1]["my_booking"]
    assert mine["eta_minutes"] == 3 and mine["eta_real_seconds"] == 30 and 1.2 <= mine["remaining_km"] <= 1.8


def test_a_booking_goes_on_when_the_route_never_arrived(api, clock, monkeypatch):
    """The server was restarted while it waited for the router."""

    def broken(*_):
        raise RuntimeError("restart")

    monkeypatch.setattr(fleet, "_ask_router", broken)
    from app.services.user_service import get_user

    with pytest.raises(RuntimeError):
        fleet.book(get_user("user-fleet-2"), NEAR["lat"], NEAR["lng"])
    assert api("p2", "GET")[1]["my_booking"]["eta_minutes"] is None
    clock.now += fleet.ROUTE_WAIT_SECONDS + 1
    assert api("p2", "GET")[1]["my_booking"]["route_is_approximate"] is True


def test_the_demo_fleet_never_touches_real_ambulances(api, client):
    with get_db_session() as db:
        before = (db.query(AmbulanceUnit).count(), db.query(AmbulanceBooking).count())
    stored = {name: len(firebase_gw.store.query(name)) for name in ("ambulances", "trips", "emergency_requests")}
    api("one", "POST", "/bookings", **NEAR)
    with get_db_session() as db:
        assert (db.query(AmbulanceUnit).count(), db.query(AmbulanceBooking).count()) == before
    assert {name: len(firebase_gw.store.query(name)) for name in stored} == stored
    nearby = client.get("/api/ambulances/nearby?available_only=false").get_json()["ambulances"]
    assert not any(a["id"].startswith("AMB0") for a in nearby)


def test_looking_costs_almost_nothing(api):
    """Watching the map must not write to the database and reads the fleet once."""
    api("one", "GET")
    stamp = firebase_gw.store.get_doc("demo_fleet", "state")["updated_at"]
    for _ in range(3):
        api("one", "GET")
    assert firebase_gw.store.get_doc("demo_fleet", "state")["updated_at"] == stamp


def test_without_demo_data_the_fleet_starts_switched_off(api, monkeypatch):
    firebase_gw.store.delete_doc("demo_fleet", "state")
    monkeypatch.setattr(settings, "SEED_DEMO_DATA", False)
    assert api("one", "GET")[1]["enabled"] is False


# --- Choosing an ambulance ------------------------------------------------------------------------


def test_nearby_lists_the_free_ambulances_by_arrival_time(api, monkeypatch):
    status, answer = api("one", "POST", "/nearby", lat=NEAR["lat"], lng=NEAR["lng"])
    rows = answer["ambulances"]
    assert status == 200 and len(rows) == 20 and "112" in answer["notice"]
    assert all(r["is_estimate"] and r["distance_km"] > 0 and r["eta_minutes"] >= 1 for r in rows)  # no router in the tests
    assert [r["eta_minutes"] for r in rows] == sorted(r["eta_minutes"] for r in rows)
    assert "lat" not in rows[0]

    asked = []

    def table(origins, destination):
        asked.append((len(origins), destination))
        return [{"seconds": 600 - 10 * i, "metres": 5000 - 100 * i} for i in range(len(origins) - 1)] + [None]

    monkeypatch.setattr(osm_service, "travel_table", table)
    rows = api("one", "POST", "/nearby", lat=NEAR["lat"], lng=NEAR["lng"])[1]["ambulances"]
    by_id = {r["id"]: r for r in rows}
    assert asked == [(20, (NEAR["lat"], NEAR["lng"]))]
    assert by_id["AMB001"] == {**by_id["AMB001"], "distance_km": 5.0, "eta_minutes": 11, "is_estimate": False}
    assert by_id["AMB020"]["is_estimate"]  # the router knows no road from there

    api("p2", "POST", "/bookings", **NEAR, ambulance_id="AMB003")
    api("operator", "PATCH", "/units/AMB004", status="out_of_service")
    left = {r["id"] for r in api("one", "POST", "/nearby", lat=NEAR["lat"], lng=NEAR["lng"])[1]["ambulances"]}
    assert len(left) == 18 and not left & {"AMB003", "AMB004"}

    status, answer = api("one", "POST", "/nearby", lat=12.9756, lng=77.6066)
    assert status == 422 and answer["error_code"] == "OUTSIDE_DEMO_AREA" and "km from Sapthagiri" in answer["error"]
    assert api("one", "POST", "/nearby")[0] == 422


def test_the_router_is_asked_once_for_all_ambulances(monkeypatch):
    from app.services import osm_service as module

    seen = []

    class Answer:
        def raise_for_status(self):
            pass

        def json(self):
            return {"durations": [[120.4], [None]], "distances": [[900.0], [None]]}

    monkeypatch.setattr(settings, "OSM_ENABLE_EXTERNAL_APIS", True)
    monkeypatch.setattr(settings, "OSM_ROUTING_PROVIDER", "osrm")
    monkeypatch.setattr(module.requests, "get", lambda url, **kw: seen.append((url, kw["params"])) or Answer())
    rows = osm_service.travel_table([(13.1, 77.5), (13.2, 77.6)], (13.0, 77.4))
    assert rows == [{"seconds": 120.4, "metres": 900.0}, None]
    assert seen[0][0].endswith("/table/v1/driving/77.50000,13.10000;77.60000,13.20000;77.40000,13.00000") and seen[0][1]["destinations"] == "2"

    # The first router is silent: the second one is asked, and stays the first choice from then on.
    monkeypatch.setattr(osm_service, "_good_router", "")
    seen.clear()

    def first_is_silent(url, **kw):
        seen.append(url)
        if url.startswith(settings.OSRM_BASE_URL):
            raise module.requests.ConnectTimeout("no answer")
        return Answer()

    monkeypatch.setattr(module.requests, "get", first_is_silent)
    for _ in range(2):
        assert osm_service.travel_table([(13.1, 77.5), (13.2, 77.6)], (13.0, 77.4))[0]["metres"] == 900.0
    assert [url.split("/table")[0] for url in seen] == [settings.OSRM_BASE_URL, *["https://routing.openstreetmap.de/routed-car"] * 2]

    def broken(*_, **__):
        raise module.requests.ConnectionError("no network")

    monkeypatch.setattr(module.requests, "get", broken)
    assert osm_service.travel_table([(13.1, 77.5)], (13.0, 77.4)) is None


def test_a_patient_chooses_an_ambulance_and_nobody_else_gets_it(api):
    status, answer = api("one", "POST", "/bookings", **NEAR, ambulance_id="AMB016")
    booking = answer["booking"]
    assert status == 201 and booking["ambulance"]["id"] == "AMB016" and booking["chosen_by_patient"]
    assert "chosen by the patient" in booking["timeline"][1]["note"]
    unit = next(u for u in api("one", "GET")[1]["units"] if u["id"] == "AMB016")
    assert unit["status"] == "assigned" and not unit["is_available"] and unit["is_mine"]
    status, answer = api("p2", "POST", "/bookings", **NEAR, ambulance_id="AMB016")
    assert status == 409 and answer["error_code"] == "AMBULANCE_NOT_AVAILABLE" and "AMB016" in answer["error"]
    assert api("p2", "GET")[1]["my_booking"] is None
    for wrong, code in (("AMB099", 404), (7, 422), ("demo-amb-01", 404)):
        assert api("p2", "POST", "/bookings", **NEAR, ambulance_id=wrong)[0] == code


def test_the_same_ambulance_chosen_by_many_at_once_is_given_once(app, api):
    from concurrent.futures import ThreadPoolExecutor

    from app.services.user_service import get_user

    api("one", "GET")
    patients = [get_user(f"user-fleet-{n}") for n in range(2, 10)]

    def choose(patient):
        try:
            return fleet.book(patient, NEAR["lat"], NEAR["lng"], ambulance_id="AMB009")["ambulance"]["id"]
        except fleet.FleetError as err:
            return err.code

    with ThreadPoolExecutor(8) as pool:
        answers = sorted(pool.map(choose, patients))
    assert answers == ["AMB009"] + ["AMBULANCE_NOT_AVAILABLE"] * 7


# --- Operations ------------------------------------------------------------------------------------


def test_out_of_service_stands_still_cannot_be_booked_and_goes_on_later(api, clock):
    clock.now += 12
    status, answer = api("operator", "PATCH", "/units/AMB002", status="out_of_service")
    assert status == 200

    def look(view=None):
        return next(u for u in (view or api("operator", "GET")[1])["units"] if u["id"] == "AMB002")

    stopped = look(answer["fleet"])
    assert stopped["status"] == "out_of_service" and not stopped["is_available"] and stopped["speed_kmh"] == 0
    api("operator", "PATCH", "/units/AMB002", status="out_of_service")  # a second click changes nothing
    clock.now += 300
    later = look()
    assert (later["lat"], later["lng"]) == (stopped["lat"], stopped["lng"])
    status, answer = api("one", "POST", "/bookings", **NEAR, ambulance_id="AMB002")
    assert status == 409 and answer["error_code"] == "AMBULANCE_NOT_AVAILABLE"
    back = look(api("operator", "PATCH", "/units/AMB002", status="available")[1]["fleet"])
    assert back["status"] == "available" and (back["lat"], back["lng"]) == (stopped["lat"], stopped["lng"])
    clock.now += 10
    assert (look()["lat"], look()["lng"]) != (stopped["lat"], stopped["lng"])

    booked = api("one", "POST", "/bookings", **NEAR)[1]["booking"]["ambulance"]["id"]
    status, answer = api("operator", "PATCH", f"/units/{booked}", status="out_of_service")
    assert status == 409 and answer["error_code"] == "FLEET_BUSY"
    assert api("operator", "PATCH", "/units/AMB002", status="exploded")[0] == 422
    assert api("operator", "PATCH", "/units/AMB077", status="available")[0] == 404


def test_the_operator_moves_a_trip_through_its_steps(api, clock):
    booking = api("one", "POST", "/bookings", **NEAR)[1]["booking"]
    seen = []
    for _ in range(5):
        status, answer = api("operator", "POST", f"/bookings/{booking['id']}/next-step")
        assert status == 200
        seen.append(answer["booking"]["status"])
        unit = next(u for u in answer["fleet"]["units"] if u["id"] == booking["ambulance"]["id"])
        if seen[-1] in ("arrived", "patient_picked_up"):
            assert haversine_km(unit["lat"], unit["lng"], NEAR["lat"], NEAR["lng"]) < 0.02
        if seen[-1] == "reached_hospital":
            goal = booking["destination"]
            assert haversine_km(unit["lat"], unit["lng"], goal["lat"], goal["lng"]) < 0.02
        if seen[-1] == "on_the_way":  # the drive itself is not shortened
            assert answer["booking"]["remaining_km"] > 0 and answer["booking"]["eta_minutes"] >= 1
    assert seen == ["on_the_way", "arrived", "patient_picked_up", "reached_hospital", "completed"]
    assert api("operator", "POST", f"/bookings/{booking['id']}/next-step")[0] == 404
    assert api("one", "GET")[1]["my_booking"] is None
    past = api("one", "GET", "/bookings")[1]["bookings"][0]
    assert past["status"] == "completed" and [s["timestamp"] for s in past["timeline"]] == sorted(s["timestamp"] for s in past["timeline"])


def test_test_bookings_show_many_trips_at_once(api, clock):
    api("one", "POST", "/bookings", **NEAR)
    status, answer = api("operator", "POST", "/test-bookings", count=4)
    assert status == 200 and len(answer["bookings"]) == 4 and all(b["is_test"] for b in answer["bookings"])
    active = answer["fleet"]["active_bookings"]
    assert len(active) == 5 and len({b["ambulance"]["id"] for b in active}) == 5 and len({str(b["pickup"]) for b in active}) == 5
    mine = api("one", "GET", "/bookings")[1]
    assert [b["is_test"] for b in mine["bookings"]] == [False] and "totals" not in mine
    for wrong in (0, 6, 1.5, "many"):
        assert api("operator", "POST", "/test-bookings", count=wrong)[0] == 422
    clock.now += 3 * 3600
    done = api("operator", "GET", "/bookings")[1]["bookings"]
    assert [b["status"] for b in done] == ["completed"] * 5


def test_the_demo_operator_may_only_run_the_simulation(api, client):
    status, answer = api("operator", "POST", "/control", action="pause")
    assert status == 200 and answer["fleet"]["status"] == "paused"
    head = {"Authorization": f"Bearer {api.tokens['operator']}"}
    for path in ("/api/admin/overview", "/api/admin/users", "/api/admin/audit-logs"):
        assert client.get(path, headers=head).status_code == 403
    assert client.get("/api/appointments", headers=head).get_json().get("appointments") == []
    # Nobody can give this right to themselves.
    made = client.post("/api/auth/register", json={"email": "fleet.sneaky@example.org", "password": "Str0ng!Passw0rd", "full_name": "Sneaky Staff", "role": "hospital_staff", "staff_subrole": "demo_fleet_operator", "hospital_invite_code": "none"})
    assert made.status_code == 422
    client.patch("/api/auth/profile", json={"full_name": "Fleet Patient", "staff_subrole": "demo_fleet_operator"}, headers={"Authorization": f"Bearer {api.tokens.get('p2') or (api('p2', 'GET') and api.tokens['p2'])}"})
    assert api("p2", "POST", "/control", action="reset")[0] == 403


# --- Home page and live connection ------------------------------------------------------------------


def test_the_public_view_shows_movement_but_no_people(api, client, clock):
    booking = api("one", "POST", "/bookings", **NEAR, ambulance_id="AMB005")[1]["booking"]
    answer = client.get("/api/demo-fleet/public")
    view = answer.get_json()
    assert answer.status_code == 200 and len(view["units"]) == 20 and view["is_demo"] and "112" in view["notice"]
    assert view["reference"]["lat"] == UNIVERSITY["lat"] and "my_booking" not in view and "active_bookings" not in view
    assert all("driver" not in u and "booking_id" not in u for u in view["units"])
    hidden = next(u for u in view["units"] if u["id"] == "AMB005")
    assert hidden["position_hidden"] and hidden["lat"] is None and hidden["path"] == []
    assert booking["booking_id"] not in answer.get_data(as_text=True)
    assert client.get("/api/demo-fleet/units/AMB005/route").get_json() == {"id": "AMB005", "points": [], "on_trip": True, "is_approximate": False}
    assert client.get("/api/demo-fleet/units/AMB055/route").status_code == 404
    before = {u["id"]: (u["lat"], u["lng"]) for u in view["units"] if u["lat"]}
    clock.now += 4
    after = {u["id"]: (u["lat"], u["lng"]) for u in client.get("/api/demo-fleet/public").get_json()["units"] if u["lat"]}
    assert all(before[i] != after[i] for i in before)


def wait_for(check, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        found = check()
        if found:
            return found
        time.sleep(0.02)
    raise AssertionError("nothing happened in time")


@pytest.fixture
def live(app, monkeypatch):
    from app import socketio

    monkeypatch.setattr(broadcaster, "seconds", 0.05)
    people = []

    def connect():
        people.append(socketio.test_client(app))
        return people[-1]

    yield connect
    for person in people:
        if person.is_connected():
            person.disconnect()
    wait_for(lambda: not broadcaster.running)  # the background task ends with the last viewer


def test_positions_arrive_over_the_live_connection_and_stay_private(api, live, clock):
    api("one", "GET"), api("p2", "GET")
    one, two = live(), live()
    one.emit("demo_fleet_watch", {"token": api.tokens["one"]})
    two.emit("demo_fleet_watch", {"token": api.tokens["p2"]})

    def newest(person):
        views = [m["args"][0] for m in person.get_received() if m["name"] == "demo_fleet"]
        return views[-1] if views else None

    first = wait_for(lambda: newest(one))
    clock.now += 2
    second = wait_for(lambda: (v := newest(one)) and positions(v) != positions(first) and v)
    assert len(second["units"]) == 20 and all(positions(second)[i] != positions(first)[i] for i in positions(first))

    booking = api("one", "POST", "/bookings", **NEAR, ambulance_id="AMB003")[1]["booking"]
    mine = wait_for(lambda: (v := newest(one)) and v["my_booking"] and v)
    assert mine["my_booking"]["booking_id"] == booking["booking_id"]
    theirs = wait_for(lambda: (v := newest(two)) and any(u["position_hidden"] for u in v["units"] if "position_hidden" in u) and v)
    assert theirs["my_booking"] is None and booking["booking_id"] not in str(theirs) and str(NEAR["lat"]) not in str(theirs)

    assert broadcaster.viewer_count() == 2 and broadcaster.running
    one.emit("demo_fleet_leave")
    two.disconnect()
    wait_for(lambda: not broadcaster.running)
    assert broadcaster.viewer_count() == 0


def test_the_live_connection_needs_a_sign_in_and_has_a_limit(api, live, monkeypatch):
    person = live()
    for data in (None, {}, {"token": "wrong"}, {"token": 5}, "text"):
        person.emit("demo_fleet_watch", data)
        assert [m["args"][0]["error_code"] for m in person.get_received() if m["name"] == "demo_fleet_error"] == ["SIGN_IN_REQUIRED"]
    assert not broadcaster.running
    api("one", "GET")
    monkeypatch.setattr("app.services.demo_fleet_live.MAX_VIEWERS", 0)
    person.emit("demo_fleet_watch", {"token": api.tokens["one"]})
    assert [m["args"][0]["error_code"] for m in person.get_received() if m["name"] == "demo_fleet_error"] == ["TOO_MANY_VIEWERS"]


def test_a_fleet_stored_by_the_older_version_is_replaced(api, clock):
    booking = api("one", "POST", "/bookings", **NEAR)[1]["booking"]
    state = firebase_gw.store.get_doc("demo_fleet", "state")
    old = {**{k: v for k, v in state.items() if k != "v"}, "size": 15, "radius_km": 5.0, "speed": 10}
    firebase_gw.store.set_doc("demo_fleet", "state", old)
    firebase_gw.store.delete_doc("demo_fleet", "state")
    firebase_gw.store.set_doc("demo_fleet", "state", old)
    view = api("one", "GET")[1]
    assert len(view["units"]) == 20 and view["radius_km"] == 8 and view["speed"] == 10 and view["my_booking"] is None
    past = api("one", "GET", "/bookings")[1]["bookings"]
    assert [(b["id"], b["status"]) for b in past] == [(booking["id"], "cancelled")] and "updated" in past[0]["cancellation_reason"]


def test_a_road_keeps_its_time_and_never_stands_still():
    line = [[13.0, 77.5], [13.01, 77.5], [13.01, 77.51], [13.02, 77.51]]
    for loop in (False, True):
        road = fleet.Road(line, 400, loop=loop)
        assert road.driven(0) == 0 and abs(road.driven(400) - road.metres) < 0.01 and road.driven(9999) == road.driven(400)
        way = [road.driven(s) for s in range(401)]
        assert all(b > a for a, b in zip(way, way[1:]))
        corner = min(range(401), key=lambda s: abs(way[s] - road.reach[1]))
        assert road.speed_kmh(corner) < 0.6 * max(road.speed_kmh(s) for s in range(401))  # it brakes for the bend
    nowhere = fleet.Road([[13.0, 77.5], [13.0, 77.5]], 20)
    assert nowhere.metres == 0 and nowhere.at_second(10)[:2] == (13.0, 77.5) and nowhere.speed_kmh(5) == 0
