"""City generation: a SUMO road network plus procedurally zoned buildings.

The road network is produced by SUMO's `netgenerate` when SUMO is available,
so the vehicles driven by SUMO and the roads drawn in the UI are the same
geometry. Without SUMO an equivalent grid is synthesised in Python.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field

import numpy as np

GRID_N = 7
GRID_LEN = 160.0
ROAD_HALF_WIDTH = 9.0


@dataclass
class Building:
    x0: float
    y0: float
    x1: float
    y1: float
    h: float
    kind: str  # residential | commercial | tower | industrial


@dataclass
class Zone:
    name: str
    kind: str  # park | stadium | downtown | industrial
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def center(self) -> tuple[float, float]:
        return ((self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2)


@dataclass
class World:
    width: float
    height: float
    roads: list[list[tuple[float, float]]]
    road_lanes: list[int]
    junctions: list[tuple[float, float]]
    buildings: list[Building]
    zones: list[Zone]
    net_file: str | None = None
    sumo_home: str | None = None
    building_boxes: np.ndarray = field(default_factory=lambda: np.zeros((0, 5)))

    def zone(self, kind: str) -> Zone | None:
        return next((z for z in self.zones if z.kind == kind), None)

    def to_json(self) -> dict:
        return {
            "width": self.width,
            "height": self.height,
            "roads": [{"points": r, "lanes": l} for r, l in zip(self.roads, self.road_lanes)],
            "junctions": self.junctions,
            "buildings": [
                {"x0": b.x0, "y0": b.y0, "x1": b.x1, "y1": b.y1, "h": b.h, "kind": b.kind}
                for b in self.buildings
            ],
            "zones": [
                {"name": z.name, "kind": z.kind, "x0": z.x0, "y0": z.y0, "x1": z.x1, "y1": z.y1}
                for z in self.zones
            ],
            "mobilityEngine": "SUMO" if self.net_file else "built-in",
        }


def find_sumo_home() -> str | None:
    env = os.environ.get("SUMO_HOME")
    if env and os.path.isdir(env):
        return env
    try:
        import sumo  # type: ignore

        return sumo.SUMO_HOME
    except Exception:
        pass
    binary = shutil.which("sumo")
    if binary:
        return os.path.dirname(os.path.dirname(os.path.realpath(binary)))
    return None


def _generate_sumo_net(sumo_home: str, out_dir: str) -> str | None:
    netgenerate = os.path.join(sumo_home, "bin", "netgenerate")
    if not os.path.exists(netgenerate):
        netgenerate = shutil.which("netgenerate") or ""
    if not netgenerate:
        return None
    net = os.path.join(out_dir, "city.net.xml")
    cmd = [
        netgenerate,
        "--grid",
        f"--grid.number={GRID_N}",
        f"--grid.length={GRID_LEN}",
        "--default.lanenumber=2",
        "--default.speed=13.9",
        "--tls.guess=true",
        "--no-turnarounds=true",
        "--offset.disable-normalization=true",
        "-o",
        net,
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=60)
    except Exception:
        return None
    return net


def _roads_from_net(net_file: str) -> tuple[list[list[tuple[float, float]]], list[int], list[tuple[float, float]]]:
    import sumolib  # type: ignore

    net = sumolib.net.readNet(net_file)
    seen: set[tuple] = set()
    roads, lanes = [], []
    for edge in net.getEdges():
        if edge.getFunction() == "internal":
            continue
        a = edge.getFromNode().getCoord()
        b = edge.getToNode().getCoord()
        key = tuple(sorted([tuple(round(v, 1) for v in a), tuple(round(v, 1) for v in b)]))
        if key in seen:
            continue
        seen.add(key)
        roads.append([(float(a[0]), float(a[1])), (float(b[0]), float(b[1]))])
        lanes.append(edge.getLaneNumber() * 2)
    junctions = [tuple(map(float, n.getCoord())) for n in net.getNodes()]
    return roads, lanes, junctions


def _synthetic_roads() -> tuple[list[list[tuple[float, float]]], list[int], list[tuple[float, float]]]:
    roads, lanes, junctions = [], [], []
    for i in range(GRID_N):
        for j in range(GRID_N):
            x, y = i * GRID_LEN, j * GRID_LEN
            junctions.append((x, y))
            if i + 1 < GRID_N:
                roads.append([(x, y), (x + GRID_LEN, y)])
                lanes.append(4)
            if j + 1 < GRID_N:
                roads.append([(x, y), (x, y + GRID_LEN)])
                lanes.append(4)
    return roads, lanes, junctions


def _zone_buildings(rng: np.random.Generator, extent: float) -> tuple[list[Building], list[Zone]]:
    buildings: list[Building] = []
    zones: list[Zone] = []
    nblocks = GRID_N - 1
    center = extent / 2
    park_blocks = {(0, 4), (4, 1)}
    stadium_block = (5, 4)
    industrial = {(0, 0), (1, 0), (5, 0)}
    for bi in range(nblocks):
        for bj in range(nblocks):
            x0 = bi * GRID_LEN + ROAD_HALF_WIDTH
            y0 = bj * GRID_LEN + ROAD_HALF_WIDTH
            x1 = (bi + 1) * GRID_LEN - ROAD_HALF_WIDTH
            y1 = (bj + 1) * GRID_LEN - ROAD_HALF_WIDTH
            if (bi, bj) in park_blocks:
                zones.append(Zone(f"Park {len(zones) + 1}", "park", x0, y0, x1, y1))
                continue
            if (bi, bj) == stadium_block:
                zones.append(Zone("Arena", "stadium", x0, y0, x1, y1))
                continue
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            dist = np.hypot(cx - center, cy - center) / center
            downtown = dist < 0.38
            if downtown and not any(z.kind == "downtown" for z in zones):
                zones.append(Zone("Downtown", "downtown", center - 0.38 * center, center - 0.38 * center,
                                  center + 0.38 * center, center + 0.38 * center))
            if (bi, bj) in industrial:
                kind, lots = "industrial", 2
                zones.append(Zone(f"Industrial {sum(z.kind == 'industrial' for z in zones) + 1}", "industrial", x0, y0, x1, y1))
            elif downtown:
                kind, lots = "tower", 2
            elif dist < 0.75:
                kind, lots = "commercial", 3
            else:
                kind, lots = "residential", 3
            w = (x1 - x0) / lots
            h_ = (y1 - y0) / lots
            for li in range(lots):
                for lj in range(lots):
                    if kind == "residential" and rng.random() < 0.15:
                        continue
                    pad = 4 + rng.random() * 4
                    bx0 = x0 + li * w + pad
                    by0 = y0 + lj * h_ + pad
                    bx1 = x0 + (li + 1) * w - pad
                    by1 = y0 + (lj + 1) * h_ - pad
                    if kind == "tower":
                        height = 45 + rng.random() * 90 * (1 - dist)
                    elif kind == "commercial":
                        height = 14 + rng.random() * 26
                    elif kind == "industrial":
                        height = 8 + rng.random() * 8
                    else:
                        height = 6 + rng.random() * 10
                    buildings.append(Building(bx0, by0, bx1, by1, float(height), kind))
    return buildings, zones


def build_world(seed: int = 7, use_sumo: bool = True) -> World:
    rng = np.random.default_rng(seed)
    extent = (GRID_N - 1) * GRID_LEN
    sumo_home = find_sumo_home() if use_sumo else None
    net_file = None
    if sumo_home:
        out_dir = tempfile.mkdtemp(prefix="twin-sumo-")
        net_file = _generate_sumo_net(sumo_home, out_dir)
    if net_file:
        roads, lanes, junctions = _roads_from_net(net_file)
    else:
        roads, lanes, junctions = _synthetic_roads()
        sumo_home = None
    buildings, zones = _zone_buildings(rng, extent)
    boxes = np.array([[b.x0, b.y0, b.x1, b.y1, b.h] for b in buildings], dtype=np.float32)
    return World(
        width=extent,
        height=extent,
        roads=roads,
        road_lanes=lanes,
        junctions=junctions,
        buildings=buildings,
        zones=zones,
        net_file=net_file,
        sumo_home=sumo_home,
        building_boxes=boxes,
    )
