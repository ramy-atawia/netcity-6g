"""Pedestrian mobility: Random Waypoint model constrained to sidewalks.

Waypoints are drawn along the street grid (sidewalks sit just outside the
road carriageway). During events a share of pedestrians pick waypoints in the
event zone instead, producing realistic crowd build-up and dispersal.
"""

from __future__ import annotations

import numpy as np

from ..world import GRID_LEN, GRID_N, ROAD_HALF_WIDTH, World


class Pedestrians:
    def __init__(self, world: World, n: int, seed: int = 11):
        self.world = world
        self.rng = np.random.default_rng(seed)
        self.pos = np.zeros((0, 2))
        self.wp = np.zeros((0, 2))
        self.speed = np.zeros(0)
        self.pause = np.zeros(0)
        self.ids: list[str] = []
        self._counter = 0
        self.hotspot: tuple[float, float, float] | None = None
        self.hotspot_share = 0.0
        self.resize(n)

    def _sidewalk_point(self, k: int) -> np.ndarray:
        line = self.rng.integers(GRID_N, size=k) * GRID_LEN
        along = self.rng.random(k) * (GRID_N - 1) * GRID_LEN
        side = np.where(self.rng.random(k) < 0.5, -1, 1) * (ROAD_HALF_WIDTH + 2)
        horiz = self.rng.random(k) < 0.5
        x = np.where(horiz, along, line + side)
        y = np.where(horiz, line + side, along)
        return np.clip(np.stack([x, y], axis=1), 0, self.world.width)

    def _waypoints(self, k: int) -> np.ndarray:
        pts = self._sidewalk_point(k)
        if self.hotspot and k:
            cx, cy, r = self.hotspot
            mask = self.rng.random(k) < self.hotspot_share
            m = int(mask.sum())
            if m:
                ang = self.rng.random(m) * 2 * np.pi
                rad = np.sqrt(self.rng.random(m)) * r
                pts[mask] = np.stack([cx + rad * np.cos(ang), cy + rad * np.sin(ang)], axis=1)
        return pts

    def resize(self, n: int) -> None:
        cur = len(self.ids)
        if n > cur:
            k = n - cur
            self.pos = np.vstack([self.pos, self._sidewalk_point(k)])
            self.wp = np.vstack([self.wp, self._waypoints(k)])
            self.speed = np.concatenate([self.speed, 0.8 + self.rng.random(k) * 0.9])
            self.pause = np.concatenate([self.pause, self.rng.random(k) * 20])
            for _ in range(k):
                self._counter += 1
                self.ids.append(f"ped{self._counter}")
        elif n < cur:
            self.pos, self.wp = self.pos[:n], self.wp[:n]
            self.speed, self.pause = self.speed[:n], self.pause[:n]
            self.ids = self.ids[:n]

    def set_hotspot(self, center: tuple[float, float] | None, radius: float = 60, share: float = 0.0) -> None:
        self.hotspot = (center[0], center[1], radius) if center else None
        self.hotspot_share = share
        if center:
            k = len(self.ids)
            redirect = self.rng.random(k) < share * 0.5
            self.wp[redirect] = self._waypoints(int(redirect.sum()))

    def step(self, dt: float, speedup: float = 1.0) -> None:
        if not len(self.ids):
            return
        moving = self.pause <= 0
        self.pause = np.maximum(0, self.pause - dt)
        d = self.wp - self.pos
        dist = np.hypot(d[:, 0], d[:, 1])
        stepd = self.speed * dt * speedup
        arrive = moving & (dist <= stepd)
        go = moving & ~arrive
        self.pos[go] += d[go] / dist[go, None] * stepd[go, None]
        if arrive.any():
            self.pos[arrive] = self.wp[arrive]
            k = int(arrive.sum())
            self.wp[arrive] = self._waypoints(k)
            self.pause[arrive] = self.rng.random(k) * 30
