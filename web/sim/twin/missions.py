"""Missions: scored challenges that reward evidence-backed operation, not just outcomes.

Objectives are judged on a 10 s rolling average.
Score = 60 % objectives held + 20 % budget + 20 % evidence discipline
(how many applied changes crossed the trust boundary with enough confidence).
"""

from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .engine import Twin

HOLD_TARGET = 0.8
GRACE_S = 20.0
SMOOTH_TICKS = 10

CONCERT_SAT = 0.66
BLACKOUT_URLLC = 0.9
RUSH_EMBB = 0.82
RUSH_URLLC = 0.93
FESTIVAL_SAT = 0.6
FESTIVAL_EMBB = 0.72

MISSIONS: dict[str, dict] = {
    "concert": {
        "title": "Concert night",
        "brief": "A sold-out show at the Arena at 19:30. Keep the critical links in the Arena district on target "
                 "and the rest of the city served, without blowing the budget.",
        "clock": 19.5, "profile": "weekday", "triggers": ["stadium"], "duration": 300, "budget": 120_000,
        "objectives": [
            {"metric": "zone:arena:urllcSla", "min": 0.92, "label": "Arena URLLC SLA ≥ 92%"},
            {"metric": "satisfaction", "min": CONCERT_SAT, "label": f"City demand served ≥ {CONCERT_SAT:.0%}"},
        ],
        "constraints": [{"metric": "urllcSla", "min": 0.9}],
    },
    "festival": {
        "title": "Festival afternoon",
        "brief": "A weekend music festival fills the parks at 15:00 with video streamers and XR headsets. "
                 "Keep the city served and video smooth with a modest budget.",
        "clock": 15.0, "profile": "festival", "triggers": [], "duration": 300, "budget": 100_000,
        "objectives": [
            {"metric": "satisfaction", "min": FESTIVAL_SAT, "label": f"City demand served ≥ {FESTIVAL_SAT:.0%}"},
            {"metric": "embbSla", "min": FESTIVAL_EMBB, "label": f"eMBB SLA ≥ {FESTIVAL_EMBB:.0%}"},
        ],
        "constraints": [{"metric": "urllcSla", "min": 0.9}],
    },
    "blackout": {
        "title": "Morning blackout",
        "brief": "A macro site loses power at 08:00 as the commute starts. Restore service quickly without "
                 "letting critical links suffer.",
        "clock": 8.0, "profile": "weekday", "triggers": ["outage"], "duration": 240, "budget": 60_000,
        "objectives": [
            {"metric": "satisfaction", "min": 0.86, "label": "City demand served ≥ 86%"},
            {"metric": "urllcSla", "min": BLACKOUT_URLLC, "label": f"URLLC SLA ≥ {BLACKOUT_URLLC:.0%}"},
        ],
        "constraints": [{"metric": "satisfaction", "min": 0.8}, {"metric": "urllcSla", "min": 0.85}],
    },
    "rush": {
        "title": "Rush hour",
        "brief": "150 extra vehicles flood the grid at 08:00. Keep video streams and critical links healthy.",
        "clock": 8.0, "profile": "weekday", "triggers": ["rush_hour"], "duration": 300, "budget": 80_000,
        "objectives": [
            {"metric": "embbSla", "min": RUSH_EMBB, "label": f"eMBB SLA ≥ {RUSH_EMBB:.0%}"},
            {"metric": "urllcSla", "min": RUSH_URLLC, "label": f"URLLC SLA ≥ {RUSH_URLLC:.0%}"},
        ],
        "constraints": [{"metric": "urllcSla", "min": 0.9}],
    },
}


def _grade(score: float) -> str:
    return "S" if score >= 92 else "A" if score >= 82 else "B" if score >= 70 else "C" if score >= 55 else "D"


class Missions:
    def __init__(self, twin: "Twin"):
        self.twin = twin
        self.active: dict | None = None
        self.results: list[dict] = []

    def catalog(self) -> list[dict]:
        return [{"key": k, "title": m["title"], "brief": m["brief"], "duration": m["duration"], "budget": m["budget"],
                 "objectives": [o["label"] for o in m["objectives"]],
                 "best": max((r["score"] for r in self.results if r["key"] == k), default=None)} for k, m in MISSIONS.items()]

    def start(self, key: str) -> dict:
        if key not in MISSIONS:
            raise ValueError("unknown mission")
        m = MISSIONS[key]
        tw = self.twin
        tw.reset()
        with tw.lock:
            tw.set_profile(m["profile"])
            tw.clock = (tw.clock // 86400) * 86400 + m["clock"] * 3600
            for _ in range(5):
                tw.tick()
            for trig in m["triggers"]:
                tw.trigger(trig)
            tw.paused = False
            tw.lab.constraints = list(m["constraints"])
            self.active = {
                "key": key, "title": m["title"], "started": tw.t, "duration": m["duration"], "budget": m["budget"],
                "capex0": tw.capex, "power0": tw.kpis.get("powerKw", 0.0),
                "objectives": [{**o, "ok": 0, "total": 0, "now": None, "met": None, "buf": deque(maxlen=SMOOTH_TICKS)}
                               for o in m["objectives"]],
                "done": False, "result": None,
            }
            tw.insights.post(f"Mission started: {m['title']}. {m['brief']}", "warn")
        return self.to_json()

    def stop(self) -> None:
        if self.active and not self.active["done"]:
            self.twin.insights.post(f"Mission abandoned: {self.active['title']}", "info")
        self.active = None
        self.twin.lab.constraints = []

    def _value(self, metric: str) -> float | None:
        tw = self.twin
        if metric.startswith("zone:"):
            _, zone, key = metric.split(":")
            z = next((z for z in tw.insights.zone_kpis if z["key"] == zone), None)
            return None if z is None else float(z[key])
        v = tw.kpis.get(metric)
        return None if v is None else float(v)

    def update(self) -> None:
        a = self.active
        if a is None or a["done"]:
            return
        tw = self.twin
        elapsed = tw.t - a["started"]
        for o in a["objectives"]:
            raw = self._value(o["metric"])
            if raw is None:
                continue
            o["buf"].append(raw)
            v = sum(o["buf"]) / len(o["buf"])
            o["now"] = round(v, 4)
            if "min" in o:
                met = v >= o["min"]
            elif "max" in o:
                met = v <= o["max"]
            else:
                met = v <= o["maxRelative"] * a["power0"]
            o["met"] = met
            if elapsed >= GRACE_S:
                o["total"] += 1
                o["ok"] += int(met)
        if elapsed >= a["duration"]:
            self._finish()

    def _finish(self) -> None:
        a = self.active
        tw = self.twin
        holds = [o["ok"] / o["total"] if o["total"] else 0.0 for o in a["objectives"]]
        spent = tw.capex - a["capex0"]
        budget = a["budget"]
        budget_score = 1.0 if spent <= budget else max(0.0, 1 - (spent - budget) / max(budget, 25_000))
        applied = [x for x in tw.lab.applied if x["t"] >= a["started"]]
        if applied:
            evidence = sum(1.0 if x["cleared"] and not x["override"] else min(1.0, x["confidence"] / max(x["required"], 1e-6)) * 0.4
                           for x in applied) / len(applied)
        else:
            evidence = 1.0 if all(h >= HOLD_TARGET for h in holds) else 0.5
        obj_score = sum(min(1.0, h / HOLD_TARGET) for h in holds) / len(holds)
        score = round(60 * obj_score + 20 * budget_score + 20 * evidence, 1)
        result = {
            "key": a["key"], "title": a["title"], "score": score, "grade": _grade(score), "t": tw.t, "clock": tw.clock_str(),
            "objectives": [{"label": o["label"], "held": round(h, 3), "passed": h >= HOLD_TARGET} for o, h in zip(a["objectives"], holds)],
            "spent": spent, "budget": budget, "budgetScore": round(budget_score, 2), "evidenceScore": round(evidence, 2),
            "actions": len(applied), "overrides": sum(x["override"] for x in applied),
            "breakdown": {"objectives": round(60 * obj_score, 1), "budget": round(20 * budget_score, 1), "evidence": round(20 * evidence, 1)},
        }
        a["done"], a["result"] = True, result
        self.results.append(result)
        tw.paused = True
        tw.lab.constraints = []
        tw.insights.post(f"Mission complete: {a['title']} scored {score:.0f} ({result['grade']})", "good")

    def to_json(self) -> dict | None:
        a = self.active
        if a is None:
            return None
        tw = self.twin
        return {
            "key": a["key"], "title": a["title"], "elapsed": round(min(tw.t - a["started"], a["duration"]), 1),
            "duration": a["duration"], "budget": a["budget"], "spent": tw.capex - a["capex0"], "grace": GRACE_S,
            "objectives": [{"label": o["label"], "now": o["now"], "met": o["met"],
                            "held": round(o["ok"] / o["total"], 3) if o["total"] else None,
                            "metric": o["metric"], "target": o.get("min", o.get("max", round(o.get("maxRelative", 0) * a["power0"], 3))),
                            "kind": "min" if "min" in o else "max"} for o in a["objectives"]],
            "done": a["done"], "result": a["result"],
        }
