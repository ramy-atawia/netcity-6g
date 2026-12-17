"""Vehicle mobility: SUMO (via libsumo/TraCI) with a pure-Python fallback."""

from __future__ import annotations

import os
from dataclasses import dataclass

import numpy as np

from ..world import GRID_LEN, GRID_N, World


@dataclass
class VehicleState:
    vid: str
    x: float
    y: float
    speed: float
    angle: float


class SumoVehicles:
    """Drives vehicles with the SUMO microscopic traffic simulator.

    Uses libsumo (in-process) when importable, falling back to TraCI which
    talks to a `sumo` subprocess over a socket. Demand is injected at run time
    so scenarios (rush hour, events) can change the fleet size on the fly.
    """

    engine_name = "SUMO"

    def __init__(self, world: World, seed: int = 7):
        assert world.net_file and world.sumo_home
        self.world = world
        self.rng = np.random.default_rng(seed)
        self.target = 140
        self._counter = 0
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
        self.edges = [e for e in self.traci.edge.getIDList() if not e.startswith(":")]
        raw = str(self.traci.getVersion()[1]) if hasattr(self.traci, "getVersion") else ""
        self.version = raw.replace("SUMO", "").strip()

    def _spawn(self, n: int, hotspot: tuple[float, float] | None) -> None:
        for _ in range(n):
            src = self.edges[self.rng.integers(len(self.edges))]
            if hotspot is not None and self.rng.random() < 0.6:
                dst = self._edge_near(hotspot)
            else:
                dst = self.edges[self.rng.integers(len(self.edges))]
            if src == dst:
                continue
            try:
                route = self.traci.simulation.findRoute(src, dst)
                if len(route.edges) < 2:
                    continue
                self._counter += 1
                rid = f"r{self._counter}"
                vid = f"veh{self._counter}"
                self.traci.route.add(rid, list(route.edges))
                self.traci.vehicle.add(vid, rid, departLane="best", departSpeed="max")
            except Exception:
                continue

    def _edge_near(self, p: tuple[float, float]) -> str:
        best, bd = self.edges[0], 1e18
        for e in self.edges[:: max(1, len(self.edges) // 80)]:
            shape = self.traci.lane.getShape(f"{e}_0")
            mx = (shape[0][0] + shape[-1][0]) / 2
            my = (shape[0][1] + shape[-1][1]) / 2
            d = (mx - p[0]) ** 2 + (my - p[1]) ** 2
            if d < bd:
                best, bd = e, d
        return best

    def step(self, hotspot: tuple[float, float] | None = None) -> list[VehicleState]:
        count = self.traci.vehicle.getIDCount()
        if count < self.target:
            self._spawn(min(12, self.target - count), hotspot)
        self.traci.simulationStep()
        out = []
        for vid in self.traci.vehicle.getIDList():
            x, y = self.traci.vehicle.getPosition(vid)
            out.append(VehicleState(vid, x, y, self.traci.vehicle.getSpeed(vid), self.traci.vehicle.getAngle(vid)))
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

    def __init__(self, world: World, seed: int = 7):
        self.rng = np.random.default_rng(seed)
        self.target = 140
        self.cars: dict[str, dict] = {}
        self._counter = 0

    def _new_car(self) -> None:
        i, j = self.rng.integers(GRID_N), self.rng.integers(GRID_N)
        self._counter += 1
        self.cars[f"veh{self._counter}"] = {
            "pos": np.array([i * GRID_LEN, j * GRID_LEN], dtype=float),
            "node": (int(i), int(j)),
            "next": self._pick_next((int(i), int(j))),
            "speed": 8 + self.rng.random() * 6,
            "trip": int(self.rng.integers(6, 20)),
        }

    def _pick_next(self, node: tuple[int, int]) -> tuple[int, int]:
        opts = [(node[0] + dx, node[1] + dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))]
        opts = [o for o in opts if 0 <= o[0] < GRID_N and 0 <= o[1] < GRID_N]
        return opts[self.rng.integers(len(opts))]

    def step(self, hotspot: tuple[float, float] | None = None) -> list[VehicleState]:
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
            out.append(VehicleState(vid, float(c["pos"][0]), float(c["pos"][1]), c["speed"], angle))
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
