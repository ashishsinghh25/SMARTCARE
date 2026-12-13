"""Routes on the stored roads: a small invented town first, then the real file of the area around the university."""
import math
import time

import pytest

from app.config.settings import settings
from app.services import demo_fleet_service as fleet
from app.services import local_roads
from app.services.ambulance_tracking_service import clear_route_cache, road_route
from app.services.osm_service import haversine_km, osm_service

UNIVERSITY = (13.0704, 77.5021)

# A street square of about 1.1 km. Junctions: 0 south-west, 1 south-east, 2 north-east, 3 north-west.
#   3 ---- 2      The south side (0 -> 1) is one-way to the east, everything else is open both ways.
#   |      |      The north side is slow.
#   0 -->- 1
SW, SE, NE, NW = (1300000, 7750000), (1300000, 7751000), (1301000, 7751000), (1301000, 7750000)
TOWN = [
    (0, 1, 60.0, 1080.0, True, [SW, (1300000, 7750500), SE]),
    (1, 2, 60.0, 1106.0, False, [SE, NE]),
    (2, 3, 300.0, 1080.0, False, [NE, NW]),
    (3, 0, 60.0, 1106.0, False, [NW, SW]),
]


@pytest.fixture
def town():
    return local_roads.RoadNet(local_roads.pack([13.0, 77.5], 4, TOWN))


@pytest.fixture
def stored_roads(monkeypatch):
    monkeypatch.setattr(settings, "LOCAL_ROADS_ENABLED", True)


def test_the_way_follows_the_streets_and_the_one_way_sign(town):
    there = town.route((13.0001, 77.5025), (13.0001, 77.5075))
    assert there["points"] == [(13.0, 77.5025), (13.0, 77.505), (13.0, 77.5075)]
    assert there["seconds"] == pytest.approx(30) and there["metres"] == pytest.approx(540)
    # Back: the street is one-way, so it goes round the whole square.
    back = town.route((13.0001, 77.5075), (13.0001, 77.5025))
    assert back["points"] == [(13.0, 77.5075), (13.0, 77.51), (13.01, 77.51), (13.01, 77.5), (13.0, 77.5), (13.0, 77.5025)]
    assert back["seconds"] == pytest.approx(15 + 60 + 300 + 60 + 15)


def test_the_faster_way_wins_and_times_agree_with_routes(town):
    # From the west side to the middle of the east side: over the one-way street, not over the slow north side.
    start, goal = (13.004, 77.5), (13.005, 77.51)
    found = town.route(start, goal)
    assert found["seconds"] == pytest.approx(0.4 * 60 + 60 + 30) and (13.0, 77.505) in found["points"]
    assert town.times([start, (13.2, 77.5)], goal) == [{"seconds": found["seconds"], "metres": found["metres"]}, None]
    assert town.route((13.2, 77.5), goal) is None and town.times([start], (13.2, 77.5)) is None


def test_backwards_on_the_road_of_the_goal(town):
    found = town.route((13.01, 77.505), (13.002, 77.51))
    assert found["points"] == [(13.01, 77.505), (13.01, 77.51), (13.002, 77.51)]
    same_road = town.route((13.008, 77.51), (13.002, 77.51))
    assert same_road["points"] == [(13.008, 77.51), (13.002, 77.51)] and same_road["seconds"] == pytest.approx(36)


def test_every_pickup_place_hospital_and_patrol_is_connected(stored_roads):
    places = [(p["lat"], p["lng"]) for p in fleet.options()["places"]]
    hospitals = [(d["lat"], d["lng"]) for d in fleet.destinations()]
    patrols = [road.points[0] for road, _, _ in fleet._loops()]
    for goal in (*places, *hospitals):
        rows = local_roads.times([tuple(p) for p in patrols], goal)
        assert rows and all(rows), goal
        for start, row in zip(patrols, rows):
            assert row["metres"] >= haversine_km(*start, *goal) * 1000 * 0.9 - 250  # never shorter than the direct line


def test_a_stored_route_has_no_jumps(stored_roads):
    for start, goal in ((UNIVERSITY, (13.0328, 77.5332)), ((13.0328, 77.5332), UNIVERSITY), ((13.0919, 77.4881), (13.048, 77.5001))):
        began = time.perf_counter()
        found = local_roads.route(start, goal)
        assert time.perf_counter() - began < 5
        points = found["points"]
        length = sum(math.hypot((a[0] - b[0]) * 110_574, (a[1] - b[1]) * 108_430) for a, b in zip(points, points[1:]))
        assert length == pytest.approx(found["metres"], rel=0.03)
        assert haversine_km(*points[0], *start) < 0.7 and haversine_km(*points[-1], *goal) < 0.7
        assert 8 < found["metres"] / found["seconds"] * 3.6 < 60


def test_the_app_uses_the_stored_roads_when_no_service_answers(client, stored_roads):
    route = osm_service.compute_route(origin_lat=13.0919, origin_lng=77.4881, dest_lat=13.0480, dest_lng=77.5001)
    assert route["provider"] == "local_roads" and route["is_approximate"] is False and len(route["waypoints"]) > 10
    assert osm_service.travel_table([UNIVERSITY], (13.048, 77.5001))[0]["metres"] > 2000
    # Delhi is not in the file: an honest straight line.
    far = osm_service.compute_route(origin_lat=28.61, origin_lng=77.20, dest_lat=28.65, dest_lng=77.25)
    assert far["provider"] == "straight_line_estimate" and far["is_approximate"] is True


def test_a_real_booking_gets_a_road_route_too(client, stored_roads):
    clear_route_cache()
    remaining = road_route((13.0919, 77.4881), (13.0480, 77.5001))
    assert remaining["source"] == "local_roads" and remaining["is_approximate"] is False and "OpenStreetMap" in remaining["label"]
    clear_route_cache()


def test_a_demo_ambulance_drives_on_roads_without_any_service(stored_roads):
    leg = fleet._ask_router((13.0823, 77.5001), (13.0430, 77.5126))
    assert leg["approximate"] is False and leg["provider"] == "local_roads" and len(leg["points"]) > 10
    assert not any(row["is_estimate"] for row in fleet._minutes_to([(13.0823, 77.5001), (13.033, 77.5332)], UNIVERSITY))
