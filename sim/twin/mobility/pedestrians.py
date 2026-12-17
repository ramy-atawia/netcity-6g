"""Pedestrian mobility: persona-driven Random Waypoint model.

Each pedestrian has a persona (commuter, student, tourist, office worker) whose
daily routine biases where its next waypoint is drawn: offices downtown during
working hours, tourists in parks and at the arena, commuters heading in or out
with the rush hours. Street waypoints snap to sidewalks; parks and the arena are
walkable. During events a share of everyone heads to the event zone.
"""

from __future__ import annotations

import numpy as np

from ..traffic import PERSONAS
from ..world import GRID_LEN, GRID_N, ROAD_HALF_WIDTH, World, Zone

SIDEWALK = ROAD_HALF_WIDTH + 2


class Pedestrians:
    def __init__(self, world: World, n: int, seed: int = 11):
        self.world = world
        self.rng = np.random.default_rng(seed)
        self.pos = np.zeros((0, 2))
        self.wp = np.zeros((0, 2))
        self.speed = np.zeros(0)
        self.pause = np.zeros(0)
        self.persona = np.zeros(0, dtype=int)
        self.via = np.zeros((0, 2))
        self.has_via = np.zeros(0, dtype=bool)
        self.ids: list[str] = []
        self._counter = 0
        self.hour = 8.0
        self.mix = {p: 1.0 for p in PERSONAS}
        self.hotspot: tuple[float, float, float] | None = None
        self.hotspot_share = 0.0
        self.zones = {k: [z for z in world.zones if z.kind == k] for k in ("park", "stadium", "downtown")}
        self.resize(n)

    # ------------------------------------------------------------ waypoints
    def _sidewalk_point(self, k: int) -> np.ndarray:
        line = self.rng.integers(GRID_N, size=k) * GRID_LEN
        along = self.rng.random(k) * (GRID_N - 1) * GRID_LEN
        side = np.where(self.rng.random(k) < 0.5, -1, 1) * SIDEWALK
        horiz = self.rng.random(k) < 0.5
        x = np.where(horiz, along, line + side)
        y = np.where(horiz, line + side, along)
        return np.clip(np.stack([x, y], axis=1), 0, self.world.width)

    def _snap(self, p: np.ndarray) -> np.ndarray:
        gx = np.round(p[:, 0] / GRID_LEN) * GRID_LEN
        gy = np.round(p[:, 1] / GRID_LEN) * GRID_LEN
        dx = np.abs(p[:, 0] - gx)
        dy = np.abs(p[:, 1] - gy)
        sx = np.where(p[:, 0] >= gx, SIDEWALK, -SIDEWALK)
        sy = np.where(p[:, 1] >= gy, SIDEWALK, -SIDEWALK)
        out = p.copy()
        use_x = dx < dy
        out[use_x, 0] = gx[use_x] + sx[use_x]
        out[~use_x, 1] = gy[~use_x] + sy[~use_x]
        return np.clip(out, 0, self.world.width)

    def _in_zone(self, z: Zone, k: int, walkable: bool) -> np.ndarray:
        p = np.stack([z.x0 + self.rng.random(k) * (z.x1 - z.x0), z.y0 + self.rng.random(k) * (z.y1 - z.y0)], axis=1)
        return p if walkable else self._snap(p)

    def _targets(self, persona: str) -> tuple[list[Zone], bool, float]:
        """Zones this persona heads to now, whether they are walkable, and how strongly."""
        h = self.hour
        down = self.zones["downtown"]
        if persona == "office":
            return (down, False, 0.8) if 8 <= h < 18 else (down, False, 0.2)
        if persona == "commuter":
            if 7 <= h < 10:
                return down, False, 0.7
            return [], False, 0.0
        if persona == "student":
            if 10 <= h < 16:
                return self.zones["park"], True, 0.5
            if h >= 19 or h < 1:
                return self.zones["stadium"] + down, False, 0.5
            return [], False, 0.0
        return self.zones["park"] + self.zones["stadium"] + down, True, 0.7

    def _waypoints(self, idx: np.ndarray) -> np.ndarray:
        k = len(idx)
        pts = self._sidewalk_point(k)
        if not k:
            return pts
        for pi, name in enumerate(PERSONAS):
            sel = np.where(self.persona[idx] == pi)[0]
            if not len(sel):
                continue
            zones, walkable, strength = self._targets(name)
            if not zones:
                continue
            go = sel[self.rng.random(len(sel)) < strength]
            for j in go:
                z = zones[int(self.rng.integers(len(zones)))]
                pts[j] = self._in_zone(z, 1, walkable or z.kind in ("park", "stadium"))[0]
        if self.hotspot:
            cx, cy, r = self.hotspot
            mask = self.rng.random(k) < self.hotspot_share
            m = int(mask.sum())
            if m:
                ang = self.rng.random(m) * 2 * np.pi
                rad = np.sqrt(self.rng.random(m)) * r
                pts[mask] = np.stack([cx + rad * np.cos(ang), cy + rad * np.sin(ang)], axis=1)
        return pts

    def _sidewalk_line(self, v: np.ndarray) -> np.ndarray:
        g = np.round(v / GRID_LEN) * GRID_LEN
        return np.clip(np.where(v >= g, g + SIDEWALK, g - SIDEWALK), 0, self.world.width)

    def _route(self, idx: np.ndarray) -> None:
        """Insert a corner so walkers follow sidewalks instead of cutting through blocks."""
        p = self.pos[idx]
        q = self.wp[idx]
        on_vertical = np.abs(p[:, 0] - self._sidewalk_line(p[:, 0])) < 1.0
        via = np.where(on_vertical[:, None],
                       np.stack([p[:, 0], self._sidewalk_line(q[:, 1])], axis=1),
                       np.stack([self._sidewalk_line(q[:, 0]), p[:, 1]], axis=1))
        self.via[idx] = via
        self.has_via[idx] = np.hypot(*(via - p).T) > 2

    # ------------------------------------------------------------- population
    def resize(self, n: int) -> None:
        cur = len(self.ids)
        if n > cur:
            k = n - cur
            keys = list(self.mix)
            w = np.array([self.mix[p] for p in keys], dtype=float)
            names = self.rng.choice(len(keys), size=k, p=w / w.sum())
            new_persona = np.array([PERSONAS.index(keys[i]) for i in names], dtype=int)
            self.persona = np.concatenate([self.persona, new_persona])
            self.pos = np.vstack([self.pos, self._sidewalk_point(k)])
            self.speed = np.concatenate([self.speed, 0.8 + self.rng.random(k) * 0.9])
            self.pause = np.concatenate([self.pause, self.rng.random(k) * 20])
            self.wp = np.vstack([self.wp, np.zeros((k, 2))])
            self.via = np.vstack([self.via, np.zeros((k, 2))])
            self.has_via = np.concatenate([self.has_via, np.zeros(k, dtype=bool)])
            new_idx = np.arange(cur, n)
            self.wp[new_idx] = self._waypoints(new_idx)
            self._route(new_idx)
            for _ in range(k):
                self._counter += 1
                self.ids.append(f"ped{self._counter}")
        elif n < cur:
            self.pos, self.wp = self.pos[:n], self.wp[:n]
            self.speed, self.pause = self.speed[:n], self.pause[:n]
            self.persona = self.persona[:n]
            self.via, self.has_via = self.via[:n], self.has_via[:n]
            self.ids = self.ids[:n]

    def set_hotspot(self, center: tuple[float, float] | None, radius: float = 60, share: float = 0.0) -> None:
        self.hotspot = (center[0], center[1], radius) if center else None
        self.hotspot_share = share
        if center:
            k = len(self.ids)
            redirect = np.where(self.rng.random(k) < share * 0.5)[0]
            self.wp[redirect] = self._waypoints(redirect)
            self._route(redirect)

    def step(self, dt: float, hour: float, speedup: float = 1.0) -> None:
        self.hour = hour
        if not len(self.ids):
            return
        moving = self.pause <= 0
        self.pause = np.maximum(0, self.pause - dt)
        target = np.where(self.has_via[:, None], self.via, self.wp)
        d = target - self.pos
        dist = np.hypot(d[:, 0], d[:, 1])
        stepd = self.speed * dt * speedup
        arrive = moving & (dist <= stepd)
        go = moving & ~arrive
        self.pos[go] += d[go] / dist[go, None] * stepd[go, None]
        if arrive.any():
            idx = np.where(arrive)[0]
            self.pos[idx] = target[idx]
            corner = idx[self.has_via[idx]]
            self.has_via[corner] = False
            done = idx[~np.isin(idx, corner)]
            if len(done):
                self.wp[done] = self._waypoints(done)
                self._route(done)
                self.pause[done] = self.rng.random(len(done)) * 30
