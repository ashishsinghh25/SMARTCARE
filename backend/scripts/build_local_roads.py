"""Build data/roads/sapthagiri_roads.bin.gz: the roads around Sapthagiri NPS University for app/services/local_roads.py.

Run it only to get newer roads; the finished file is part of the project. It asks OpenStreetMap (Overpass)
for 16 squares. A square that was downloaded before is not asked again, so the script can simply be started
once more when the free servers are busy.

    cd "D:\\DTI PROJECT\\backend"
    python scripts/build_local_roads.py --raw "D:\\some empty folder"

Roads: OpenStreetMap contributors, Open Database Licence (ODbL) 1.0, https://www.openstreetmap.org/copyright
"""
import argparse
import gzip
import json
import math
import sys
import time
from collections import Counter
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.local_roads import FILE, SCALE, pack  # noqa: E402

SERVERS = ("https://overpass-api.de/api/interpreter", "https://maps.mail.ru/osm/tools/overpass/api/interpreter")
HEADERS = {"User-Agent": "local-road-builder/1.0"}
CENTRE, HALF_LAT, HALF_LNG, SQUARES = (13.0704, 77.5021), 0.104, 0.1068, 4  # about 23 x 23 km
RADIUS_METRES = 11_000  # roads further from the university are left out
# Usual speed in the city in km/h. These are estimates, not speed limits.
SPEED = {"motorway": 60, "trunk": 42, "primary": 34, "secondary": 30, "tertiary": 26, "unclassified": 22, "residential": 18, "living_street": 10}
KINDS = "|".join([*SPEED, *(f"{kind}_link" for kind in ("motorway", "trunk", "primary", "secondary", "tertiary"))])
CLOSED = {"no", "private"}


def download(raw: Path, patience: float = 1800) -> list[dict]:
    end, turn = time.time() + patience, 0
    squares = [(i, j) for i in range(SQUARES) for j in range(SQUARES)]
    while missing := [(i, j) for i, j in squares if not (raw / f"t{i}{j}.json").exists()]:
        if time.time() > end:
            raise SystemExit(f"{len(missing)} squares are missing. The servers are busy: start the script again later.")
        for i, j in missing:
            south, west = CENTRE[0] - HALF_LAT + i * 2 * HALF_LAT / SQUARES, CENTRE[1] - HALF_LNG + j * 2 * HALF_LNG / SQUARES
            box = f"{south:.5f},{west:.5f},{south + 2 * HALF_LAT / SQUARES:.5f},{west + 2 * HALF_LNG / SQUARES:.5f}"
            question = f'[out:json][timeout:60];way[highway~"^({KINDS})$"]({box});out body geom qt;'
            try:
                answer = requests.post(SERVERS[turn % 2], data={"data": question}, headers=HEADERS, timeout=70)
                answer.raise_for_status()
                found = answer.json()
                if found.get("remark") or not found["elements"]:
                    raise ValueError(found.get("remark"))
                (raw / f"t{i}{j}.json").write_bytes(answer.content)
                print(f"square {i}{j}: {len(found['elements'])} roads", flush=True)
            except (requests.RequestException, ValueError, KeyError) as err:
                print(f"square {i}{j}: {type(err).__name__}, asked again later", flush=True)
            time.sleep(3)
        turn += 1
    roads = {}
    for i, j in squares:
        for way in json.loads((raw / f"t{i}{j}.json").read_text(encoding="utf-8"))["elements"]:
            roads[way["id"]] = way
    return list(roads.values())


def metres(a, b) -> float:
    return math.hypot((a[0] - b[0]) * 110_574, (a[1] - b[1]) * 111_320 * math.cos(math.radians(CENTRE[0])))


def simpler(points: list, tolerance: float = 3.0) -> list:
    """The same line with fewer points, nowhere further away than the tolerance in metres."""
    if len(points) < 3:
        return points
    (ay, ax), (by, bx), k = points[0], points[-1], math.cos(math.radians(CENTRE[0]))
    dy, dx = (by - ay) * 110_574, (bx - ax) * 111_320 * k
    length = math.hypot(dy, dx)

    def away(p):
        py, px = (p[0] - ay) * 110_574, (p[1] - ax) * 111_320 * k
        return abs(py * dx - px * dy) / length if length else math.hypot(py, px)

    i = max(range(1, len(points) - 1), key=lambda n: away(points[n]))
    if away(points[i]) <= tolerance:
        return [points[0], points[-1]]
    return simpler(points[: i + 1], tolerance)[:-1] + simpler(points[i:], tolerance)


def pieces(roads: list[dict]):
    """Every road cut at its junctions: (start node, end node, points, kind, one-way)."""
    used = Counter()
    open_roads = []
    for way in roads:
        tags = way.get("tags", {})
        if tags.get("access") in CLOSED or tags.get("motor_vehicle") in CLOSED or tags.get("area") == "yes":
            continue
        open_roads.append(way)
        used.update(way["nodes"])
        used.update([way["nodes"][0], way["nodes"][-1]])  # an end is always a junction
    for way in open_roads:
        tags, nodes = way["tags"], way["nodes"]
        points = [(p["lat"], p["lon"]) for p in way["geometry"]]
        kind = tags["highway"].removesuffix("_link")
        direction = tags.get("oneway", "yes" if tags.get("junction") in ("roundabout", "circular") or tags["highway"].startswith("motorway") else "no")
        if direction in ("-1", "reverse"):
            nodes, points = nodes[::-1], points[::-1]
        one_way = direction in ("yes", "true", "1", "-1", "reverse")
        first = 0
        for i in range(1, len(nodes)):
            if used[nodes[i]] > 1 or i == len(nodes) - 1:
                if max(metres(CENTRE, points[first]), metres(CENTRE, points[i])) > RADIUS_METRES:
                    first = i
                    continue
                yield nodes[first], nodes[i], points[first : i + 1], kind, one_way
                first = i


def connected(edges: list) -> set:
    """The largest group of junctions in which every one can be reached from every other."""
    ahead, behind = {}, {}
    for start, end, _, _, one_way in edges:
        ahead.setdefault(start, []).append(end)
        behind.setdefault(end, []).append(start)
        if not one_way:
            ahead.setdefault(end, []).append(start)
            behind.setdefault(start, []).append(end)

    def reach(start, links):
        seen, todo = {start}, [start]
        while todo:
            for other in links.get(todo.pop(), ()):
                if other not in seen:
                    seen.add(other)
                    todo.append(other)
        return seen

    best, left = set(), set(ahead) & set(behind)
    while len(left) > len(best):
        start = next(iter(left))
        group = reach(start, ahead) & reach(start, behind)
        best = max(best, group, key=len)
        left -= group
    return best


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw", required=True, type=Path, help="folder for the downloaded squares")
    raw = parser.parse_args().raw
    raw.mkdir(parents=True, exist_ok=True)
    edges = list(pieces(download(raw)))
    inside = connected(edges)
    number, ways = {}, []
    for start, end, points, kind, one_way in edges:
        if start not in inside or end not in inside:
            continue
        length = sum(metres(a, b) for a, b in zip(points, points[1:]))
        line = [(round(lat * SCALE), round(lng * SCALE)) for lat, lng in simpler(points)]
        # A junction costs a moment too: braking, looking, turning.
        seconds = length / (SPEED[kind] / 3.6) + 1
        ways.append((number.setdefault(start, len(number)), number.setdefault(end, len(number)), round(seconds, 1), round(length, 1), one_way, line))
    source = "OpenStreetMap contributors, Open Database Licence (ODbL) 1.0, https://www.openstreetmap.org/copyright"
    content = pack(list(CENTRE), len(number), ways, attribution=source, made_on=time.strftime("%Y-%m-%d"))
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_bytes(gzip.compress(content, 9, mtime=0))
    print(f"{len(edges)} pieces of road, {len(ways)} kept, {len(number)} junctions, {FILE.stat().st_size // 1024} kB")


if __name__ == "__main__":
    main()
