"""Application traffic: device classes, personas, service mix, on/off sessions, diurnal load and profiles."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

# relative busy-ness per hour of day (0..23), shaped after typical urban cell-load curves
DIURNAL = {
    "weekday": np.array([0.25, 0.18, 0.13, 0.11, 0.11, 0.15, 0.3, 0.55, 0.75, 0.8, 0.82, 0.85,
                         0.9, 0.88, 0.85, 0.85, 0.9, 1.0, 1.0, 0.95, 0.9, 0.8, 0.6, 0.4]),
    "weekend": np.array([0.45, 0.35, 0.25, 0.16, 0.12, 0.11, 0.14, 0.22, 0.35, 0.5, 0.65, 0.75,
                         0.82, 0.85, 0.85, 0.85, 0.85, 0.88, 0.92, 0.95, 0.95, 0.9, 0.78, 0.6]),
}

# name: (slice index, min Mbps, max Mbps, mean session s, label)
APPS = {
    "video": (0, 5.0, 25.0, 90.0, "Video streaming"),
    "xr": (0, 80.0, 250.0, 120.0, "Holographic XR"),
    "cloud": (0, 4.0, 20.0, 120.0, "Cloud work / video calls"),
    "infotainment": (0, 8.0, 20.0, 150.0, "In-car infotainment"),
    "bus_wifi": (0, 40.0, 150.0, 1e9, "Bus passenger Wi-Fi backhaul"),
    "v2x": (1, 0.5, 2.0, 1e9, "V2X safety messages"),
    "teleop": (1, 4.0, 8.0, 1e9, "Robotaxi remote operation"),
    "telemedicine": (1, 10.0, 25.0, 1e9, "Ambulance telemedicine video"),
    "haptic": (1, 1.0, 4.0, 60.0, "Haptic / tactile internet"),
    "telemetry": (2, 0.3, 1.5, 1e9, "Fleet telemetry"),
    "sensor": (2, 0.02, 0.1, 1e9, "Sensor telemetry"),
}
APP_NAMES = list(APPS)
APP_LABELS = {k: v[4] for k, v in APPS.items()}

VEHICLE_TYPES = ["car", "bus", "truck", "ambulance", "robotaxi"]
PERSONAS = ["commuter", "student", "tourist", "office"]

# app mix per device subtype; "xr" share is scaled by the profile's XR adoption
APP_MIX = {
    "car": {"infotainment": 0.55, "v2x": 0.45},
    "bus": {"bus_wifi": 1.0},
    "truck": {"telemetry": 0.8, "v2x": 0.2},
    "ambulance": {"telemedicine": 1.0},
    "robotaxi": {"teleop": 1.0},
    "commuter": {"video": 0.75, "cloud": 0.15, "haptic": 0.06, "xr": 0.04},
    "student": {"video": 0.7, "xr": 0.15, "haptic": 0.15},
    "tourist": {"video": 0.65, "xr": 0.2, "cloud": 0.15},
    "office": {"cloud": 0.6, "video": 0.3, "haptic": 0.07, "xr": 0.03},
    "iot": {"sensor": 1.0},
}

PROFILES = {
    "weekday": {
        "label": "Weekday",
        "description": "Commuter peaks at 08:00 and 18:00, office crowds downtown.",
        "diurnal": "weekday",
        "vehicleDensity": 1.0, "pedDensity": 1.0, "xrAdoption": 1.0, "iotDensity": 1.0,
        "vehicleMix": {"car": 0.78, "bus": 0.07, "truck": 0.08, "ambulance": 0.02, "robotaxi": 0.05},
        "personaMix": {"commuter": 0.4, "student": 0.15, "tourist": 0.1, "office": 0.35},
    },
    "weekend": {
        "label": "Weekend",
        "description": "Late, flat peak; tourists and students in parks and at the arena.",
        "diurnal": "weekend",
        "vehicleDensity": 0.75, "pedDensity": 1.1, "xrAdoption": 1.4, "iotDensity": 1.0,
        "vehicleMix": {"car": 0.8, "bus": 0.06, "truck": 0.03, "ambulance": 0.02, "robotaxi": 0.09},
        "personaMix": {"commuter": 0.1, "student": 0.3, "tourist": 0.45, "office": 0.15},
    },
    "festival": {
        "label": "Festival",
        "description": "City-wide festival: dense crowds, heavy XR and live streaming.",
        "diurnal": "weekend",
        "vehicleDensity": 0.9, "pedDensity": 1.8, "xrAdoption": 2.5, "iotDensity": 1.0,
        "vehicleMix": {"car": 0.7, "bus": 0.14, "truck": 0.02, "ambulance": 0.04, "robotaxi": 0.1},
        "personaMix": {"commuter": 0.05, "student": 0.35, "tourist": 0.5, "office": 0.1},
    },
    "emergency": {
        "label": "Emergency",
        "description": "Major incident: ambulances everywhere, URLLC-critical traffic.",
        "diurnal": "weekday",
        "vehicleDensity": 0.8, "pedDensity": 0.7, "xrAdoption": 0.3, "iotDensity": 1.5,
        "vehicleMix": {"car": 0.55, "bus": 0.05, "truck": 0.05, "ambulance": 0.25, "robotaxi": 0.1},
        "personaMix": {"commuter": 0.4, "student": 0.1, "tourist": 0.1, "office": 0.4},
    },
}


def diurnal(hour: float, curve: str = "weekday") -> float:
    arr = DIURNAL[curve]
    h0 = int(hour) % 24
    h1 = (h0 + 1) % 24
    f = hour - int(hour)
    return float(arr[h0] * (1 - f) + arr[h1] * f)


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
        self.xr_adoption = 1.0

    def pick(self, weights: dict[str, float]) -> str:
        keys = list(weights)
        w = np.array([weights[k] for k in keys], dtype=float)
        return keys[int(self.rng.choice(len(keys), p=w / w.sum()))]

    def _app_for(self, subtype: str) -> str:
        mix = dict(APP_MIX[subtype])
        if "xr" in mix:
            mix["xr"] *= self.xr_adoption * self.xr_boost
        return self.pick(mix)

    def new_session(self, subtype: str) -> Session:
        app = self._app_for(subtype)
        si, lo, hi, mean_s, _ = APPS[app]
        rate = lo + self.rng.random() * (hi - lo)
        always = mean_s > 1e8
        return Session(app, si, float(rate), always, float(self.rng.exponential(30)))

    def step(self, s: Session, subtype: str, dt: float, load_factor: float) -> None:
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
            fresh = self.new_session(subtype)
            s.app, s.slice_idx, s.rate = fresh.app, fresh.slice_idx, fresh.rate
            s.active = True
            s.timer = float(self.rng.exponential(APPS[s.app][3]))
