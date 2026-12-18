"""Vehicle mobility: SUMO (via libsumo/TraCI) with a pure-Python fallback.

Vehicles are typed (car, bus, truck, ambulance, robotaxi) with SUMO vehicle
types of matching length/speed, and their origin-destination pairs follow the
time of day: inbound commutes in the morning, outbound in the evening and
nightlife trips towards the arena at night.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import numpy as np

from ..world import GRID_LEN, GRID_N, World

VTYPE_PARAMS = {
    # length m, max speed m/s, accel, speed factor
    "car": (4.5, 15.0, 2.6, 1.0),
    "bus": (12.0, 12.0, 1.2, 0.9),
    "truck": (9.0, 12.5, 1.3, 0.9),
    "ambulance": (6.0, 22.0, 3.5, 1.4),
    "robotaxi": (4.8, 13.9, 2.2, 0.95),
}


@dataclass
class VehicleState:
    vid: str
    x: float
    y: float
    speed: float
    angle: float
    vtype: str


def od_mode(hour: float) -> str:
    if 6.5 <= hour < 10:
        return "inbound"
    if 16 <= hour < 19.5:
        return "outbound"
    if hour >= 20 or hour < 2:
        return "nightlife"
    return "mixed"


def _pick_type(rng: np.random.Generator, mix: dict[str, float]) -> str:
    keys = list(mix)
    w = np.array([mix[k] for k in keys], dtype=float)
    return keys[int(rng.choice(len(keys), p=w / w.sum()))]


class SumoVehicles:
    """Drives vehicles with the SUMO microscopic traffic simulator."""

    engine_name = "SUMO"

    def __init__(self, world: World, seed: int = 7):
        assert world.net_file and world.sumo_home
        self.world = world
        self.rng = np.random.default_rng(seed)
        self.target = 140
        self.mix: dict[str, float] = {"car": 1.0}
        self._counter = 0
        self.types: dict[str, str] = {}
        try:
            import libsumo as traci  # type: ignore

            self.api = "libsumo"
        except Exception:
            import traci  # type: ignore

            self.api = "traci"
        self.traci = traci
        binary = os.path.join(world.sumo_home, "bin", "sumo")
        self.traci.start([
            binary,
            "-n", world.net_file,
            "--step-length", "1",
            "--no-step-log", "true",
            "--no-warnings", "true",
            "--seed", str(seed),
            "--time-to-teleport", "60",
            "--collision.action", "none",
        ])
        for name, (length, vmax, accel, sf) in VTYPE_PARAMS.items():
            self.traci.vehicletype.copy("DEFAULT_VEHTYPE", name)
            self.traci.vehicletype.setLength(name, length)
            self.traci.vehicletype.setMaxSpeed(name, vmax)
            self.traci.vehicletype.setAccel(name, accel)
            self.traci.vehicletype.setSpeedFactor(name, sf)
        self.edges = [e for e in self.traci.edge.getIDList() if not e.startswith(":")]
        center = world.width / 2
        self.edge_mid: dict[str, tuple[float, float]] = {}
        for e in self.edges:
            shape = self.traci.lane.getShape(f"{e}_0")
            self.edge_mid[e] = ((shape[0][0] + shape[-1][0]) / 2, (shape[0][1] + shape[-1][1]) / 2)
        dist = {e: np.hypot(p[0] - center, p[1] - center) for e, p in self.edge_mid.items()}
        self.inner = [e for e in self.edges if dist[e] < 260]
        self.outer = [e for e in self.edges if dist[e] > 380]
        arena = world.zone("stadium")
        ac = arena.center if arena else (center, center)
        self.arena_edges = sorted(
            self.edges, key=lambda e: np.hypot(self.edge_mid[e][0] - ac[0], self.edge_mid[e][1] - ac[1]))[:8]
        raw = str(self.traci.getVersion()[1]) if hasattr(self.traci, "getVersion") else ""
        self.version = raw.replace("SUMO", "").strip()
        self.signals = self._signals()

    def _signals(self) -> list[dict]:
        out = []
        for tls in self.traci.trafficlight.getIDList():
            seen = set()
            for idx, links in enumerate(self.traci.trafficlight.getControlledLinks(tls)):
                if not links:
                    continue
                in_lane = links[0][0]
                if in_lane in seen:
                    continue
                seen.add(in_lane)
                shape = self.traci.lane.getShape(in_lane)
                (x0, y0), (x1, y1) = shape[-2], shape[-1]
                out.append({"tls": tls, "i": idx, "x": round(x1, 1), "y": round(y1, 1),
                            "dx": round(x1 - x0, 2), "dy": round(y1 - y0, 2)})
        return out

    def signal_states(self) -> str:
        cache: dict[str, str] = {}
        chars = []
        for s in self.signals:
            st = cache.get(s["tls"])
            if st is None:
                st = self.traci.trafficlight.getRedYellowGreenState(s["tls"])
                cache[s["tls"]] = st
            chars.append(st[s["i"]] if s["i"] < len(st) else "r")
        return "".join(chars)

    def _choose(self, pool: list[str]) -> str:
        return pool[int(self.rng.integers(len(pool)))]

    def _od(self, mode: str, hotspot) -> tuple[str, str]:
        r = self.rng.random()
        if hotspot is not None and r < 0.6:
            return self._choose(self.edges), self._choose(self.arena_edges)
        if mode == "inbound" and r < 0.7:
            return self._choose(self.outer), self._choose(self.inner)
        if mode == "outbound" and r < 0.7:
            return self._choose(self.inner), self._choose(self.outer)
        if mode == "nightlife" and r < 0.5:
            return self._choose(self.edges), self._choose(self.arena_edges + self.inner)
        return self._choose(self.edges), self._choose(self.edges)

    def _spawn(self, n: int, mode: str, hotspot) -> None:
        for _ in range(n):
            src, dst = self._od(mode, hotspot)
            if src == dst:
                continue
            vtype = _pick_type(self.rng, self.mix)
            try:
                route = self.traci.simulation.findRoute(src, dst)
                if len(route.edges) < 2:
                    continue
                self._counter += 1
                rid = f"r{self._counter}"
                vid = f"{vtype}{self._counter}"
                self.traci.route.add(rid, list(route.edges))
                self.traci.vehicle.add(vid, rid, typeID=vtype, departLane="best", departSpeed="max")
                self.types[vid] = vtype
            except Exception:
                continue

    def step(self, hour: float = 12.0, hotspot: tuple[float, float] | None = None) -> list[VehicleState]:
        count = self.traci.vehicle.getIDCount()
        if count < self.target:
            self._spawn(min(12, self.target - count), od_mode(hour), hotspot)
        self.traci.simulationStep()
        out = []
        for vid in self.traci.vehicle.getIDList():
            x, y = self.traci.vehicle.getPosition(vid)
            out.append(VehicleState(vid, x, y, self.traci.vehicle.getSpeed(vid), self.traci.vehicle.getAngle(vid),
                                    self.types.get(vid, "car")))
        if len(self.types) > 4 * max(len(out), 50):
            live = {v.vid for v in out}
            self.types = {k: v for k, v in self.types.items() if k in live}
        return out

    def close(self) -> None:
        try:
            self.traci.close()
        except Exception:
            pass


class GridVehicles:
    """Fallback: vehicles drive the grid with random turns at intersections."""

    engine_name = "Built-in grid"
    version = ""
    signals: list[dict] = []

    def __init__(self, world: World, seed: int = 7):
        self.rng = np.random.default_rng(seed)
        self.target = 140
        self.mix: dict[str, float] = {"car": 1.0}
        self.cars: dict[str, dict] = {}
        self._counter = 0

    def signal_states(self) -> str:
        return ""

    def _new_car(self) -> None:
        i, j = self.rng.integers(GRID_N), self.rng.integers(GRID_N)
        vtype = _pick_type(self.rng, self.mix)
        self._counter += 1
        self.cars[f"{vtype}{self._counter}"] = {
            "pos": np.array([i * GRID_LEN, j * GRID_LEN], dtype=float),
            "node": (int(i), int(j)),
            "next": self._pick_next((int(i), int(j))),
            "speed": VTYPE_PARAMS[vtype][1] * (0.5 + self.rng.random() * 0.4),
            "trip": int(self.rng.integers(6, 20)),
            "vtype": vtype,
        }

    def _pick_next(self, node: tuple[int, int]) -> tuple[int, int]:
        opts = [(node[0] + dx, node[1] + dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))]
        opts = [o for o in opts if 0 <= o[0] < GRID_N and 0 <= o[1] < GRID_N]
        return opts[self.rng.integers(len(opts))]

    def step(self, hour: float = 12.0, hotspot: tuple[float, float] | None = None) -> list[VehicleState]:
        while len(self.cars) < self.target:
            self._new_car()
        out, done = [], []
        for vid, c in self.cars.items():
            tgt = np.array(c["next"], dtype=float) * GRID_LEN
            d = tgt - c["pos"]
            dist = float(np.hypot(*d))
            if dist <= c["speed"]:
                c["pos"] = tgt
                c["node"] = c["next"]
                c["trip"] -= 1
                if c["trip"] <= 0:
                    done.append(vid)
                c["next"] = self._pick_next(c["node"])
            else:
                c["pos"] = c["pos"] + d / dist * c["speed"]
            angle = float(np.degrees(np.arctan2(d[0], d[1]))) % 360
            out.append(VehicleState(vid, float(c["pos"][0]), float(c["pos"][1]), c["speed"], angle, c["vtype"]))
        for vid in done:
            del self.cars[vid]
        while len(self.cars) > self.target:
            self.cars.pop(next(iter(self.cars)))
        return out

    def close(self) -> None:
        pass


def make_vehicles(world: World, seed: int = 7):
    if world.net_file and world.sumo_home:
        try:
            return SumoVehicles(world, seed)
        except Exception as exc:  # pragma: no cover - depends on host install
            print(f"[twin] SUMO unavailable ({exc}); using built-in grid mobility")
    return GridVehicles(world, seed)
