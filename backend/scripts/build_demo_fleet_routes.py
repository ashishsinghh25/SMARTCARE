"""Build data/demo_fleet/sapthagiri_routes.json: the roads on which the simulated demo ambulances drive.

Run it only to make new routes; the finished file is part of the project, so the demonstration needs no
map service for its patrols. Every loop follows real roads of OpenStreetMap (router: OSRM). The centre is
the checked position of the university in data/directory/sapthagiri_10km.json, it is never guessed.

    cd "D:\\DTI PROJECT\\backend"
    python scripts/build_demo_fleet_routes.py

The public servers allow about one request per second, so this takes a few minutes. With --places-only the
roads stay as they are and only the suggested pickup places are looked up again.
"""
import json
import math
import sys
import time
from pathlib import Path

import requests

DATA = Path(__file__).resolve().parents[1] / "data"
DIRECTORY_FILE = DATA / "directory" / "sapthagiri_10km.json"
OUT_FILE = DATA / "demo_fleet" / "sapthagiri_routes.json"
HEADERS = {"User-Agent": "demo-fleet-route-builder/1.0", "Accept-Language": "en"}
OSRM = "https://router.project-osrm.org/route/v1/driving/"
NOMINATIM = "https://nominatim.openstreetmap.org"

LOOPS_PER_RING = 20  # the largest fleet fits into every ring
# (largest distance from the centre in km, distances between which the loops start)
RINGS = [(3.0, 1.0, 2.2), (5.0, 3.0, 4.2), (8.0, 5.2, 7.1)]
PLACES = [
    ("Chikkabanavara railway station", "Chikkabanavara railway station"),
    ("Nagasandra metro station", "Nagasandra, Bengaluru"),
    ("Peenya Industry metro station", "Peenya Industry, Bengaluru"),
    ("Abbigere", "Abbigere, Bengaluru"),
]


def move(lat, lng, km, angle):
    return lat + km * math.cos(angle) / 110.574, lng + km * math.sin(angle) / (111.320 * math.cos(math.radians(lat)))


def distance_km(a, b):
    dy = (a[0] - b[0]) * 110.574
    dx = (a[1] - b[1]) * 111.320 * math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot(dx, dy)


def simplify(points, tolerance_km=0.004):
    """Douglas-Peucker: leave out points that lie within 4 m of the line."""
    if len(points) < 3:
        return points
    first, last = points[0], points[-1]
    span = distance_km(first, last)
    best, index = 0.0, 0
    for i in range(1, len(points) - 1):
        if span < 1e-6:
            off = distance_km(points[i], first)
        else:
            a, b = distance_km(points[i], first), distance_km(points[i], last)
            s = (a + b + span) / 2
            off = 2 * math.sqrt(max(0.0, s * (s - a) * (s - b) * (s - span))) / span
        if off > best:
            best, index = off, i
    if best <= tolerance_km:
        return [first, last]
    return simplify(points[: index + 1], tolerance_km)[:-1] + simplify(points[index:], tolerance_km)


def get_json(url, **params):
    time.sleep(1.1)
    answer = requests.get(url, params=params, headers=HEADERS, timeout=25)
    answer.raise_for_status()
    return answer.json()


def road_loop(start, size_km, angle):
    stops = [start, move(*start, size_km, angle), move(*start, size_km, angle + 1.9), start]
    path = ";".join(f"{lng:.6f},{lat:.6f}" for lat, lng in stops)
    route = get_json(OSRM + path, overview="full", geometries="geojson")["routes"][0]
    return [(c[1], c[0]) for c in route["geometry"]["coordinates"]], route["distance"], route["duration"]


def area_name(lat, lng):
    address = get_json(f"{NOMINATIM}/reverse", lat=lat, lon=lng, format="json", zoom=16).get("address", {})
    return next((address[k] for k in ("neighbourhood", "suburb", "village", "town", "city_district", "city") if (address.get(k) or "").isascii() and address.get(k)), None)


def find_places(centre, home):
    places = [{"name": "Sapthagiri NPS University", "lat": home[0], "lng": home[1], "source": centre["position_source"]}]
    (top, left), (bottom, right) = move(*home, 11, math.radians(-45)), move(*home, 11, math.radians(135))
    for label, text in PLACES:
        hits = get_json(f"{NOMINATIM}/search", q=text, format="json", limit=5, countrycodes="in", viewbox=f"{left},{top},{right},{bottom}", bounded=1)
        # A point on the map (station, quarter) is better than the middle of a whole district.
        hit = next((h for h in hits if h["osm_type"] == "node" and h["type"] != "stop" and distance_km(home, (float(h["lat"]), float(h["lon"]))) <= 8), None)
        if hit:
            places.append({"name": label, "lat": round(float(hit["lat"]), 6), "lng": round(float(hit["lon"]), 6), "source": f"https://www.openstreetmap.org/{hit['osm_type']}/{hit['osm_id']}"})
        print("place:", label, "found" if hit else "NOT FOUND, left out")
    return places


def find_loops(home):
    loops = []
    for limit, low, high in RINGS:
        for n in range(LOOPS_PER_RING):
            for attempt in range(8):
                angle = math.radians(n * 360 / LOOPS_PER_RING + attempt * 5)
                start = move(*home, low + (high - low) * ((n * 7) % LOOPS_PER_RING) / (LOOPS_PER_RING - 1), angle)
                try:
                    points, metres, seconds = road_loop(start, 0.45 + 0.1 * (attempt % 3), angle + attempt)
                except (requests.RequestException, KeyError, IndexError) as exc:
                    print("  again:", type(exc).__name__)
                    time.sleep(4)
                    continue
                if 1200 <= metres <= 12000 and max(distance_km(home, p) for p in points) <= limit and distance_km(points[0], points[-1]) < 0.02:
                    break
            else:
                raise SystemExit(f"No road loop found: ring {limit} km, number {n}")
            line = simplify(points)
            line[-1] = line[0]
            loops.append(
                {
                    "ring_km": limit,
                    "area": area_name(*points[0]),
                    "metres": round(metres),
                    "seconds": round(seconds),
                    "points": [[round(a, 5), round(b, 5)] for a, b in line],
                }
            )
            print(limit, n, loops[-1]["area"], loops[-1]["metres"], "m,", len(line), "points", flush=True)
    return loops


def build(places_only=False):
    centre = json.loads(DIRECTORY_FILE.read_text(encoding="utf-8"))["centre"]
    home = (centre["latitude"], centre["longitude"])
    loops = json.loads(OUT_FILE.read_text(encoding="utf-8"))["loops"] if places_only else find_loops(home)
    places = find_places(centre, home)
    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(
        json.dumps(
            {
                "what": "Road loops for the SIMULATED demo ambulances. No real ambulance drives here.",
                "attribution": "Roads: OpenStreetMap contributors, Open Database Licence (ODbL) 1.0, https://www.openstreetmap.org/copyright. Router: OSRM.",
                "places": places,
                "loops": loops,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )
    print("written:", OUT_FILE, OUT_FILE.stat().st_size, "bytes")


if __name__ == "__main__":
    build("--places-only" in sys.argv)
