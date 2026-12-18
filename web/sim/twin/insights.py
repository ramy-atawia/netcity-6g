"""City-level insights: per-zone KPIs, citizen happiness, map alerts and a news feed."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from .engine import Twin

ARENA_MARGIN = 40.0


@dataclass
class ZoneDef:
    key: str
    label: str
    rects: list[tuple[float, float, float, float]]

    @property
    def center(self) -> tuple[float, float]:
        xs = [(r[0] + r[2]) / 2 for r in self.rects]
        ys = [(r[1] + r[3]) / 2 for r in self.rects]
        return float(np.mean(xs)), float(np.mean(ys))


class Insights:
    def __init__(self, twin: "Twin"):
        self.twin = twin
        w = twin.world
        z = {k: [(q.x0, q.y0, q.x1, q.y1) for q in w.zones if q.kind == k] for k in ("downtown", "stadium", "park", "industrial")}
        arena = [(r[0] - ARENA_MARGIN, r[1] - ARENA_MARGIN, r[2] + ARENA_MARGIN, r[3] + ARENA_MARGIN) for r in z["stadium"]]
        self.zones = [
            ZoneDef("downtown", "Downtown", z["downtown"]),
            ZoneDef("arena", "Arena district", arena),
            ZoneDef("parks", "Parks", z["park"]),
            ZoneDef("industrial", "Industrial", z["industrial"]),
            ZoneDef("residential", "Residential", [(0, 0, w.width, w.height)]),
        ]
        self.happiness = 75.0
        self.zone_happiness = {zd.key: 75.0 for zd in self.zones}
        self.zone_kpis: list[dict] = []
        self.alerts: dict[str, dict] = {}
        self._alert_seq = 0
        self._clear_timers: dict[str, float] = {}
        self._congested_for: dict[int, float] = {}
        self.news: deque[dict] = deque(maxlen=40)

    def post(self, text: str, tone: str = "info") -> None:
        self.news.appendleft({"t": self.twin.t, "clock": self.twin.clock_str(), "text": text, "tone": tone})

    def zone_of(self, xy: np.ndarray) -> np.ndarray:
        out = np.full(len(xy), len(self.zones) - 1)
        for zi in range(len(self.zones) - 2, -1, -1):
            m = np.zeros(len(xy), dtype=bool)
            for x0, y0, x1, y1 in self.zones[zi].rects:
                m |= (xy[:, 0] >= x0) & (xy[:, 0] <= x1) & (xy[:, 1] >= y0) & (xy[:, 1] <= y1)
            out[m] = zi
        return out

    def zone_label_at(self, x: float, y: float) -> str:
        return self.zones[int(self.zone_of(np.array([[x, y]]))[0])].label

    def update(self, xy, active, demand, thr, lat, slice_idx, serving, urllc_target: float) -> None:
        n = len(xy)
        score = np.ones(n)
        sat = np.where(demand > 0, np.minimum(1.0, thr / np.maximum(demand, 1e-9)), 1.0)
        urllc = slice_idx == 1
        lat_ok = np.nan_to_num(lat, nan=1e9) <= urllc_target
        score = np.where(urllc, np.where(lat_ok & (sat >= 0.95), 1.0, 0.2), sat)
        score = np.where(serving < 0, 0.0, score)
        zone = self.zone_of(xy) if n else np.zeros(0, dtype=int)
        if active.any():
            city = float(score[active].mean()) * 100
            self.happiness = 0.92 * self.happiness + 0.08 * city
        kpis = []
        for zi, zd in enumerate(self.zones):
            m = zone == zi
            am = m & active
            d = float(demand[am].sum())
            t = float(thr[am].sum())
            um = am & urllc
            if am.any():
                self.zone_happiness[zd.key] = 0.9 * self.zone_happiness[zd.key] + 0.1 * float(score[am].mean()) * 100
            kpis.append({
                "key": zd.key,
                "label": zd.label,
                "x": round(zd.center[0], 1),
                "y": round(zd.center[1], 1),
                "devices": int(m.sum()),
                "active": int(am.sum()),
                "throughputMbps": round(t, 1),
                "demandMbps": round(d, 1),
                "satisfaction": round(t / d, 4) if d else 1.0,
                "urllcSla": round(float((lat_ok & (sat >= 0.95))[um].mean()), 4) if um.any() else 1.0,
                "urllcUes": int(um.sum()),
                "connected": round(float((serving[am] >= 0).mean()), 4) if am.any() else 1.0,
                "happiness": round(self.zone_happiness[zd.key], 1),
            })
        self.zone_kpis = kpis
        self._update_alerts()

    # ----------------------------------------------------------------- alerts
    def _raise(self, key: str, kind: str, severity: str, title: str, detail: str, x: float, y: float, target: str) -> None:
        self._clear_timers.pop(key, None)
        a = self.alerts.get(key)
        if a is None:
            self._alert_seq += 1
            self.alerts[key] = {"id": self._alert_seq, "key": key, "kind": kind, "severity": severity, "title": title,
                                "detail": detail, "x": round(x, 1), "y": round(y, 1), "target": target,
                                "since": self.twin.t}
            self.post(f"{title}: {detail}", "bad" if severity == "critical" else "warn")
        else:
            a.update(severity=severity, title=title, detail=detail, x=round(x, 1), y=round(y, 1))

    def _update_alerts(self) -> None:
        tw = self.twin
        live: set[str] = set()
        for c in tw.cells:
            if c.failed:
                key = f"outage:{c.cid}"
                live.add(key)
                self._raise(key, "outage", "critical", f"{c.name} is down",
                            f"site off air for {c.failed_for:.0f} s", c.x, c.y, c.name)
                continue
            unmet = (c.demand_mbps - c.throughput_mbps) / max(c.demand_mbps, 1e-9)
            congested = c.active and c.prb_util > 0.92 and unmet > 0.2
            self._congested_for[c.cid] = self._congested_for.get(c.cid, 0) + 1 if congested else 0
            if self._congested_for[c.cid] >= 8:
                key = f"congestion:{c.cid}"
                live.add(key)
                self._raise(key, "congestion", "warning", f"{c.name} congested",
                            f"{c.prb_util:.0%} PRBs busy, {unmet:.0%} of demand unserved", c.x, c.y, c.name)
        for z in self.zone_kpis:
            if z["urllcUes"] >= 3 and z["urllcSla"] < 0.85:
                key = f"sla:{z['key']}"
                live.add(key)
                self._raise(key, "sla", "critical", f"URLLC SLA breach in {z['label']}",
                            f"only {z['urllcSla']:.0%} of {z['urllcUes']} critical links on target", z["x"], z["y"], z["label"])
            if z["active"] >= 10 and z["satisfaction"] < 0.6:
                key = f"capacity:{z['key']}"
                live.add(key)
                self._raise(key, "capacity", "warning", f"{z['label']} short of capacity",
                            f"{z['satisfaction']:.0%} of {z['demandMbps'] / 1000:.1f} Gbps demand served", z["x"], z["y"], z["label"])
            if z["active"] >= 10 and z["connected"] < 0.9:
                key = f"coverage:{z['key']}"
                live.add(key)
                self._raise(key, "coverage", "warning", f"Coverage gaps in {z['label']}",
                            f"{1 - z['connected']:.0%} of active users without service", z["x"], z["y"], z["label"])
        for key in list(self.alerts):
            if key in live:
                continue
            self._clear_timers[key] = self._clear_timers.get(key, 0) + 1
            if self._clear_timers[key] >= 5:
                a = self.alerts.pop(key)
                self._clear_timers.pop(key, None)
                self.post(f"Resolved: {a['title']}", "good")

    def alerts_json(self) -> list[dict]:
        order = {"critical": 0, "warning": 1, "info": 2}
        return sorted(self.alerts.values(), key=lambda a: (order[a["severity"]], -a["since"]))
