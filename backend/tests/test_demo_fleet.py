"""The SIMULATED ambulance fleet around Sapthagiri NPS University."""
import pytest

from app.config.settings import settings
from app.db.models import AmbulanceBooking, AmbulanceUnit
from app.db.session import get_db_session
from app.services import demo_fleet_service as fleet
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
    emails = {"one": "demo.patient@example.org", "admin": TEST_SUPER_ADMIN_EMAIL, "doctor": "demo.doctor@example.org", "driver": "demo.driver@example.org"}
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
    assert closest > 0.15  # nobody stands on top of somebody else
    for u in before["units"]:
        assert haversine_km(UNIVERSITY["lat"], UNIVERSITY["lng"], u["lat"], u["lng"]) <= before["radius_km"] + 0.1
        assert u["is_simulated"] and u["gps_label"] == "DEMO / SIMULATED" and u["is_available"]
        assert u["vehicle_number"].startswith("DEMO-") and u["driver"]["is_fictional"] and "demo driver" in u["driver"]["name"]
        assert u["last_update"] and u["area"]

    clock.pass_by(30)
    after = api("admin", "GET")[1]
    moved = [haversine_km(*positions(before)[i], *positions(after)[i]) for i in positions(before)]
    assert all(m > 0.03 for m in moved)  # all at the same time
    assert all(m < 0.9 for m in moved)  # and nobody jumps


def test_the_default_is_15_and_the_radius_can_be_changed(api):
    view = api("one", "GET")[1]
    assert view["enabled"] and view["status"] == "running" and len(view["units"]) == 15 and view["is_demo"]
    for radius in (3, 8):
        units = api("admin", "PATCH", "/settings", radius_km=radius)[1]["fleet"]["units"]
        far = [haversine_km(UNIVERSITY["lat"], UNIVERSITY["lng"], u["lat"], u["lng"]) for u in units]
        assert max(far) <= radius + 0.1
        assert len(units) == 15
    assert max(far) > 5  # radius 8 really uses the larger area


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
    assert booking["ambulance"]["id"] == nearest["id"] and booking["compared_with"] == 15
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
    assert sorted(b["compared_with"] for b in view["active_bookings"]) == list(range(6, 16))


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
    assert view["enabled"] and view["status"] == "running" and len(view["units"]) == 15


def test_changes_that_would_break_a_running_trip_are_refused(api):
    api("admin", "PATCH", "/settings", size=20)
    far = api("admin", "GET")[1]["units"][18]
    assert api("one", "POST", "/bookings", lat=far["lat"], lng=far["lng"])[1]["booking"]["ambulance"]["id"] == far["id"]
    for change in ({"size": 10}, {"radius_km": 3}):
        status, answer = api("admin", "PATCH", "/settings", **change)
        assert status == 409 and answer["error_code"] == "FLEET_BUSY"
    view = api("admin", "GET")[1]
    assert view["size"] == 20 and view["radius_km"] == 5


def test_only_the_administrator_controls_the_fleet(api, client):
    for who in ("one", "doctor", "driver"):
        assert api(who, "POST", "/control", action="reset")[0] == 403
        assert api(who, "PATCH", "/settings", size=20)[0] == 403
    assert api("doctor", "POST", "/bookings", **NEAR)[0] == 403
    assert api("admin", "POST", "/bookings", **NEAR)[0] == 403
    for method, path in (("GET", ""), ("GET", "/options"), ("GET", "/bookings"), ("POST", "/bookings"), ("POST", "/control"), ("PATCH", "/settings")):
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
    assert mine["eta_minutes"] == 3 and mine["eta_real_seconds"] == 30 and mine["remaining_km"] == 1.5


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
    assert not any(a["id"].startswith("demo-amb-") for a in nearby)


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
