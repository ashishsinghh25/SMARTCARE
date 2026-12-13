"""Driving routes on stored roads of OpenStreetMap, without asking any service.

The free road routers on the internet do not answer every server (the online one gets no answer at all). So
the roads around Sapthagiri NPS University are part of the project: data/roads/sapthagiri_roads.json.gz, made
by scripts/build_local_roads.py. Outside that area there is no answer here (None).

Times come from a usual city speed for every kind of road. Traffic and forbidden turns are not known.
"""
from __future__ import annotations

import gzip
import heapq
import json
import math
import threading
from array import array
from bisect import bisect_left
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Optional

from app.config.settings import settings

FILE = Path(__file__).resolve().parents[2] / "data" / "roads" / "sapthagiri_roads.bin.gz"
SCALE = 100_000  # positions are stored as whole numbers: degrees x 100,000 (about one metre)
CELL = 250  # size of a search square in the same unit
REACH_METRES = 700.0  # a place further away from every stored road is outside the area
LAT_METRES = 110_574 / SCALE
TREES_KEPT = 12  # finished searches that are kept, about 1 MB each

Position = tuple[float, float]
# The file: one line of JSON, then these lists one after the other. A small server reads them in a moment, and they
# need a tenth of the memory of normal lists. ways_at and cell_ways are cut into parts by the list before them.
LISTS = {
    "start": "i", "end": "i", "seconds": "f", "metres": "f", "one_way": "b",  # of every road
    "line_at": "i", "line": "i",  # its points as x, y, dx, dy, ...
    "way_at": "i", "way_into": "i",  # roads that lead to a junction: road x 2 + 1 (forwards) or + 0 (backwards)
    "cells": "i", "cell_at": "i", "cell_ways": "i",  # roads in every search square
}  # fmt: skip


def square(x: float, y: float) -> int:
    return int(x // CELL) * 40_000 + int(y // CELL)


def pack(centre: list[float], junctions: int, ways: list[tuple], **about: Any) -> bytes:
    """The content of the file. ways: (start junction, end junction, seconds, metres, one-way, [(x, y), ...])"""
    lists = {name: array(kind) for name, kind in LISTS.items()}
    into: list[list[int]] = [[] for _ in range(junctions)]
    cells: dict[int, set[int]] = {}
    for n, (start, end, seconds, metres, one_way, points) in enumerate(ways):
        for name, value in (("start", start), ("end", end), ("seconds", seconds), ("metres", metres), ("one_way", int(one_way)), ("line_at", len(lists["line"]))):
            lists[name].append(value)
        into[end].append(n * 2 + 1)
        if not one_way:
            into[start].append(n * 2)
        (x, y), *others = points
        lists["line"].extend((x, y))
        cells.setdefault(square(x, y), set()).add(n)
        for nx, ny in others:
            steps = max(abs(nx - x), abs(ny - y)) // CELL + 1
            for k in range(1, steps + 1):
                cells.setdefault(square(x + (nx - x) * k / steps, y + (ny - y) * k / steps), set()).add(n)
            lists["line"].extend((nx - x, ny - y))
            x, y = nx, ny
    lists["line_at"].append(len(lists["line"]))
    for roads in into:
        lists["way_at"].append(len(lists["way_into"]))
        lists["way_into"].extend(roads)
    lists["way_at"].append(len(lists["way_into"]))
    for cell in sorted(cells):
        lists["cells"].append(cell)
        lists["cell_at"].append(len(lists["cell_ways"]))
        lists["cell_ways"].extend(sorted(cells[cell]))
    lists["cell_at"].append(len(lists["cell_ways"]))
    about.update(centre=centre, junctions=junctions, lengths={name: len(values) for name, values in lists.items()})
    return json.dumps(about).encode() + b"\n" + b"".join(values.tobytes() for values in lists.values())


class Spot:
    """The place on a road next to a position: which road, after which point, and how far along it (0 to 1)."""

    __slots__ = ("way", "after", "point", "part")

    def __init__(self, way: int, after: int, point: tuple[float, float], part: float) -> None:
        self.way, self.after, self.point, self.part = way, after, point, part


class RoadNet:
    def __init__(self, content: bytes) -> None:
        first, _, rest = content.partition(b"\n")
        about, at = json.loads(first), 0
        for name, kind in LISTS.items():
            values = array(kind)
            size = about["lengths"][name] * values.itemsize
            values.frombytes(rest[at : at + size])
            setattr(self, name, values)
            at += size
        self.junctions = about["junctions"]
        self.lng_metres = LAT_METRES * math.cos(math.radians(about["centre"][0]))
        self._trees: OrderedDict[Position, tuple] = OrderedDict()
        self._lock = threading.Lock()

    def points(self, way: int) -> list[tuple[int, int]]:
        line = self.line[self.line_at[way] : self.line_at[way + 1]]
        x, y = line[0], line[1]
        found = [(x, y)]
        for i in range(2, len(line), 2):
            x, y = x + line[i], y + line[i + 1]
            found.append((x, y))
        return found

    def _in_square(self, column: int, row: int) -> array:
        cell = column * 40_000 + row
        i = bisect_left(self.cells, cell)
        if i == len(self.cells) or self.cells[i] != cell:
            return array("i")
        return self.cell_ways[self.cell_at[i] : self.cell_at[i + 1]]

    def spot(self, position: Position) -> Optional[Spot]:
        """The nearest place on a road, or None when every road is too far away."""
        px, py = position[0] * SCALE, position[1] * SCALE
        column, row = int(px // CELL), int(py // CELL)
        best, best_metres = None, REACH_METRES
        for ring in range(4):
            ways: set[int] = set()
            for i in range(column - ring, column + ring + 1):
                for j in range(row - ring, row + ring + 1):
                    if max(abs(i - column), abs(j - row)) == ring:
                        ways.update(self._in_square(i, j))
            for way in ways:
                found, metres = self._nearest_on(way, px, py)
                if metres < best_metres:
                    best, best_metres = found, metres
            if best is not None and best_metres <= ring * CELL * self.lng_metres:
                break
        return best

    def _nearest_on(self, way: int, px: float, py: float) -> tuple[Spot, float]:
        points, best, gone, total = self.points(way), None, 0.0, 0.0
        for i, ((ax, ay), (bx, by)) in enumerate(zip(points, points[1:])):
            dx, dy = (bx - ax) * LAT_METRES, (by - ay) * self.lng_metres
            length = math.hypot(dx, dy)
            k = 0.0
            if length:
                k = min(1.0, max(0.0, ((px - ax) * LAT_METRES * dx + (py - ay) * self.lng_metres * dy) / length**2))
            x, y = ax + (bx - ax) * k, ay + (by - ay) * k
            away = math.hypot((px - x) * LAT_METRES, (py - y) * self.lng_metres)
            if best is None or away < best[0]:
                best, gone = (away, i, (x, y)), total + length * k
            total += length
        return Spot(way, best[1], best[2], gone / total if total else 0.0), best[0]

    def ways_to(self, position: Position, until: Iterable[int] = ()) -> Optional[tuple[Spot, array, array, array]]:
        """For every junction: seconds and metres to this position, and the road to take from there (road x 2 + direction).

        until: the search may end when these junctions are done. Only a complete search is kept."""
        with self._lock:
            if position in self._trees:
                self._trees.move_to_end(position)
                return self._trees[position]
        goal = self.spot(position)
        if goal is None:
            return None
        way, waiting = goal.way, set(until)
        time_to, metres_to = array("d", [math.inf]) * self.junctions, array("f", [math.inf]) * self.junctions
        take = array("i", [-1]) * self.junctions
        queue: list[tuple[float, int]] = []
        for junction, part, direction in ((self.start[way], goal.part, 1), (self.end[way], 1 - goal.part, 0)):
            if (direction or not self.one_way[way]) and self.seconds[way] * part < time_to[junction]:
                time_to[junction], metres_to[junction] = self.seconds[way] * part, self.metres[way] * part
                take[junction] = way * 2 + direction
                heapq.heappush(queue, (time_to[junction], junction))
        start, end, seconds, metres, way_at, way_into = self.start, self.end, self.seconds, self.metres, self.way_at, self.way_into
        push, pop = heapq.heappush, heapq.heappop
        while queue:
            soonest, junction = pop(queue)
            if soonest > time_to[junction]:
                continue
            if waiting:
                waiting.discard(junction)
                if not waiting:
                    return goal, time_to, metres_to, take
            for code in way_into[way_at[junction] : way_at[junction + 1]]:
                n = code >> 1
                before, total = start[n] if code & 1 else end[n], soonest + seconds[n]
                if total < time_to[before]:
                    time_to[before], metres_to[before], take[before] = total, metres_to[junction] + metres[n], code
                    push(queue, (total, before))
        with self._lock:
            self._trees[position] = goal, time_to, metres_to, take
            while len(self._trees) > TREES_KEPT:
                self._trees.popitem(last=False)
        return goal, time_to, metres_to, take

    def _start(self, origin: Spot, goal: Spot, time_to: array, metres_to: array) -> Optional[tuple[float, float, int, int]]:
        """The best first move: (seconds, metres, direction on the first road, next junction or -1 when the goal is on it)."""
        way = origin.way
        start, end, seconds, metres, one_way = self.start[way], self.end[way], self.seconds[way], self.metres[way], self.one_way[way]
        moves = [(seconds * (1 - origin.part) + time_to[end], metres * (1 - origin.part) + metres_to[end], 1, end)]
        if not one_way:
            moves.append((seconds * origin.part + time_to[start], metres * origin.part + metres_to[start], 0, start))
        ahead = goal.part - origin.part
        if goal.way == origin.way and (ahead >= 0 or not one_way):
            moves.append((seconds * abs(ahead), metres * abs(ahead), 1 if ahead >= 0 else 0, -1))
        best = min(moves)
        return best if math.isfinite(best[0]) else None

    def times(self, origins: list[Position], destination: Position) -> Optional[list[Optional[dict[str, float]]]]:
        found = self.ways_to(destination)
        if found is None:
            return None
        goal, time_to, metres_to, _ = found
        rows = []
        for origin in origins:
            spot = self.spot(origin)
            move = self._start(spot, goal, time_to, metres_to) if spot else None
            rows.append({"seconds": move[0], "metres": move[1]} if move else None)
        return rows

    def route(self, origin: Position, destination: Position) -> Optional[dict[str, Any]]:
        spot = self.spot(origin)
        if spot is None:
            return None
        found = self.ways_to(destination, until={self.start[spot.way], self.end[spot.way]})
        if found is None:
            return None
        goal, time_to, metres_to, take = found
        move = self._start(spot, goal, time_to, metres_to)
        if move is None:
            return None
        seconds, metres, direction, junction = move
        line = [spot.point]
        if junction == -1:
            inner = self.points(spot.way)[min(spot.after, goal.after) + 1 : max(spot.after, goal.after) + 1]
            line += inner if direction else inner[::-1]
        else:
            points = self.points(spot.way)
            line += points[spot.after + 1 :] if direction else points[spot.after :: -1]
            while True:
                way, forwards = divmod(take[junction], 2)
                points = self.points(way)
                # The road of the goal is the last one. It can also be driven through earlier: then the times differ.
                if way == goal.way and abs(time_to[junction] - self.seconds[way] * (goal.part if forwards else 1 - goal.part)) < 1e-6:
                    line += points[1 : goal.after + 1] if forwards else points[: goal.after : -1][1:]
                    break
                line += points[1:] if forwards else points[-2::-1]
                junction = self.end[way] if forwards else self.start[way]
        line.append(goal.point)
        rounded = [(round(x / SCALE, 6), round(y / SCALE, 6)) for x, y in line]
        return {"points": [p for i, p in enumerate(rounded) if i == 0 or p != rounded[i - 1]], "seconds": seconds, "metres": metres}


@lru_cache(maxsize=1)
def _net() -> Optional[RoadNet]:
    if not FILE.is_file():
        return None
    return RoadNet(gzip.decompress(FILE.read_bytes()))


def _ready() -> Optional[RoadNet]:
    return _net() if settings.LOCAL_ROADS_ENABLED else None


def _key(position: Position) -> Position:
    return round(position[0], 5), round(position[1], 5)


def route(origin: Position, destination: Position) -> Optional[dict[str, Any]]:
    """{"points": [(lat, lng), ...], "seconds", "metres"}, or None outside the stored area."""
    net = _ready()
    return net.route(_key(origin), _key(destination)) if net else None


def times(origins: list[Position], destination: Position) -> Optional[list[Optional[dict[str, float]]]]:
    """Driving time and road distance from many places to one. None outside the stored area."""
    net = _ready()
    return net.times([_key(o) for o in origins], _key(destination)) if net else None
