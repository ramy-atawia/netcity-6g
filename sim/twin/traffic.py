"""Application traffic: per-device service mix with on/off sessions and a diurnal profile."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

# relative busy-ness per hour of day (0..23), shaped after typical urban cell-load curves
DIURNAL = np.array([0.25, 0.18, 0.13, 0.11, 0.11, 0.15, 0.3, 0.55, 0.75, 0.8, 0.82, 0.85,
                    0.9, 0.88, 0.85, 0.85, 0.9, 1.0, 1.0, 0.95, 0.9, 0.8, 0.6, 0.4])

APPS = {
    # name: (slice index, min Mbps, max Mbps, mean session s)
    "video": (0, 5.0, 25.0, 90.0),
    "xr": (0, 80.0, 250.0, 120.0),
    "infotainment": (0, 8.0, 20.0, 150.0),
    "v2x": (1, 0.5, 2.0, 1e9),
    "haptic": (1, 1.0, 4.0, 60.0),
    "sensor": (2, 0.02, 0.1, 1e9),
}
APP_NAMES = list(APPS)


def diurnal(hour: float) -> float:
    h0 = int(hour) % 24
    h1 = (h0 + 1) % 24
    f = hour - int(hour)
    return float(DIURNAL[h0] * (1 - f) + DIURNAL[h1] * f)


@dataclass
class Session:
    app: str
    slice_idx: int
    rate: float
    active: bool
    timer: float


class TrafficModel:
    def __init__(self, seed: int = 5):
        self.rng = np.random.default_rng(seed)
        self.xr_boost = 1.0

    def new_session(self, kind: str) -> Session:
        r = self.rng.random()
        if kind == "vehicle":
            app = "v2x" if r < 0.4 else "infotainment"
        elif kind == "iot":
            app = "sensor"
        else:
            app = "xr" if r < 0.1 * self.xr_boost else ("haptic" if r < 0.1 * self.xr_boost + 0.06 else "video")
        si, lo, hi, _ = APPS[app]
        rate = lo + self.rng.random() * (hi - lo)
        always = APPS[app][3] > 1e8
        return Session(app, si, float(rate), always, float(self.rng.exponential(30)))

    def step(self, s: Session, kind: str, dt: float, load_factor: float) -> None:
        if APPS[s.app][3] > 1e8:
            s.active = True
            return
        s.timer -= dt
        if s.timer > 0:
            return
        if s.active:
            s.active = False
            s.timer = float(self.rng.exponential(60 / max(load_factor, 0.05)))
        else:
            if kind == "pedestrian":
                fresh = self.new_session(kind)
                s.app, s.slice_idx, s.rate = fresh.app, fresh.slice_idx, fresh.rate
            s.active = True
            s.timer = float(self.rng.exponential(APPS[s.app][3]))
