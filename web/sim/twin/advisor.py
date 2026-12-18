"""Network Advisor: finds problems, simulates candidate fixes on a copy of the RAN, recommends the best.

Every recommendation carries a what-if estimate produced by re-running the
radio link budget and scheduler with the change applied to the current user
population. Applied recommendations are followed up with the measured outcome.
An optional local LLM rewrites the explanation in plain language.
"""

from __future__ import annotations

import copy
from collections import Counter, deque
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING

import numpy as np

from .actions import apply_action
from .ran.cells import CELL_TYPES
from .ran.network import schedule
from .world import GRID_LEN, ROAD_HALF_WIDTH

if TYPE_CHECKING:
    from .engine import Twin

SCAN_PERIOD = 10.0
BIN = 80.0
OUTCOME_DELAY = 30.0
NEARBY = 160.0
SUBTYPE_WORDS = {
    "car": "drivers", "bus": "bus passengers", "truck": "trucks", "ambulance": "ambulances", "robotaxi": "robotaxis",
    "commuter": "commuters", "student": "students", "tourist": "tourists", "office": "office workers", "iot": "IoT sensors",
}


@dataclass
class Recommendation:
    id: int
    key: str
    kind: str
    title: str
    detail: str
    action: dict
    impact: dict
    cost: int = 0
    x: float | None = None
    y: float | None = None
    priority: float = 0.0
    status: str = "open"
    created: float = 0.0
    seen: float = 0.0
    narrative: str | None = None
    outcome: str | None = None
    baseline: dict = field(default_factory=dict)
    applied_at: float | None = None

    def to_json(self) -> dict:
        d = asdict(self)
        d.pop("baseline")
        d.pop("seen")
        return d


class Advisor:
    def __init__(self, twin: "Twin"):
        self.twin = twin
        self.recs: dict[str, Recommendation] = {}
        self.history: deque[Recommendation] = deque(maxlen=12)
        self.suppressed: dict[str, float] = {}
        self.last_scan = -1e9
        self._seq = 0
        self._tmp_id = 0

    def _next_tmp_id(self) -> int:
        self._tmp_id = self._tmp_id - 1 if self._tmp_id > -8 else -1
        return self._tmp_id

    # -------------------------------------------------------------- what-if
    def what_if(self, mutate=None, around: tuple[float, float] | None = None) -> dict:
        tw = self.twin
        cells = copy.deepcopy(tw.cells)
        if mutate:
            mutate(cells)
        xy, kinds, demand, sl = tw._xy, tw._kinds, tw._demand, tw._slice
        if not len(xy) or not cells:
            return {"served": 0.0, "demand": 0.0, "power": 0.0, "near": 0.0, "nearDemand": 0.0}
        load = np.array([max(c.prb_util, 0.1) for c in cells])
        lr = tw.radio.link_budget(cells, xy, kinds, load)
        serving = lr.serving
        n = len(xy)
        sinr = np.where(serving >= 0, lr.sinr_db[np.arange(n), np.maximum(serving, 0)], -30.0)
        thr, _ = schedule(cells, serving, sinr, demand, sl)
        power = sum(c.compute_power() for c in cells)
        near = near_d = 0.0
        if around is not None:
            m = np.hypot(xy[:, 0] - around[0], xy[:, 1] - around[1]) < NEARBY
            near, near_d = float(thr[m].sum()), float(demand[m].sum())
        return {"served": float(thr.sum()), "demand": float(demand.sum()), "power": power, "near": near, "nearDemand": near_d}

    def _delta(self, base: dict, alt: dict) -> dict:
        d = max(base["demand"], 1e-9)
        return {
            "servedMbps": round(alt["served"] - base["served"], 1),
            "satisfactionPts": round((alt["served"] - base["served"]) / d * 100, 1),
            "powerW": round(alt["power"] - base["power"], 1),
        }

    # ------------------------------------------------------------- scanning
    def step(self) -> None:
        tw = self.twin
        if tw.t - self.last_scan < SCAN_PERIOD or not len(tw._xy):
            self._outcomes()
            return
        self.last_scan = tw.t
        self._outcomes()
        found: list[Recommendation] = []
        base = self.what_if()
        found += self._capacity(base)
        found += self._faults(base)
        found += self._energy(base)
        found += self._policy()
        now = tw.t
        live = set()
        for r in found:
            if self.suppressed.get(r.key, -1) > now:
                continue
            cur = self.recs.get(r.key)
            if cur is None and r.x is not None:
                cur = next((o for o in self.recs.values() if o.kind == r.kind and o.x is not None
                            and o.status == "open" and np.hypot(o.x - r.x, o.y - r.y) < 150), None)
                if cur is not None:
                    # same hotspot drifting between bins: refresh the numbers, keep the site, id and narrative
                    cur.impact, cur.detail, cur.priority, cur.seen = r.impact, r.detail, r.priority, now
                    live.add(cur.key)
                    continue
            live.add(r.key)
            if cur and cur.status == "open":
                cur.title, cur.detail, cur.impact, cur.action = r.title, r.detail, r.impact, r.action
                cur.x, cur.y, cur.priority, cur.cost = r.x, r.y, r.priority, r.cost
                cur.seen = now
            elif not cur:
                self._seq += 1
                r.id, r.created, r.seen = self._seq, now, now
                self.recs[r.key] = r
                self._narrate(r)
        for key, r in list(self.recs.items()):
            if r.status == "open" and key not in live and now - r.seen > SCAN_PERIOD * 3:
                del self.recs[key]
        open_recs = sorted((r for r in self.recs.values() if r.status == "open"), key=lambda r: -r.priority)
        for r in open_recs[6:]:
            del self.recs[r.key]

    def _snap(self, x: float, y: float) -> tuple[float, float]:
        stadium = self.twin.world.zone("stadium")
        if stadium and stadium.x0 <= x <= stadium.x1 and stadium.y0 <= y <= stadium.y1:
            return x, y
        gx = round(x / GRID_LEN) * GRID_LEN
        gy = round(y / GRID_LEN) * GRID_LEN
        off = ROAD_HALF_WIDTH + 2
        if abs(x - gx) < abs(y - gy):
            x = gx + (off if x >= gx else -off)
        else:
            y = gy + (off if y >= gy else -off)
        w = self.twin.world.width
        return float(np.clip(x, 5, w - 5)), float(np.clip(y, 5, w - 5))

    def _corner(self, x: float, y: float) -> str:
        ave = int(np.clip(round(x / GRID_LEN), 0, 6))
        st = int(np.clip(round(y / GRID_LEN), 0, 6))
        ordinal = ["1st", "2nd", "3rd", "4th", "5th", "6th", "7th"][ave]
        return f"{ordinal} Ave & {'ABCDEFG'[st]} St"

    def _capacity(self, base: dict) -> list[Recommendation]:
        tw = self.twin
        xy, demand, thr = tw._xy, tw._demand, tw._thr
        unserved = np.maximum(demand - thr, 0)
        if unserved.sum() < 100:
            return []
        bx = (xy[:, 0] // BIN).astype(int)
        by = (xy[:, 1] // BIN).astype(int)
        bins: dict[tuple[int, int], float] = {}
        for i in np.where(unserved > 0)[0]:
            bins[(bx[i], by[i])] = bins.get((bx[i], by[i]), 0) + unserved[i]
        top = sorted(bins.items(), key=lambda kv: -kv[1])[:3]
        out = []
        for (gx, gy), amount in top:
            if amount < 120:
                continue
            m = (bx == gx) & (by == gy) & (unserved > 0)
            w = unserved[m]
            cx = float((xy[m, 0] * w).sum() / w.sum())
            cy = float((xy[m, 1] * w).sum() / w.sum())
            px, py = self._snap(cx, cy)
            if any(np.hypot(c.x - px, c.y - py) < 15 for c in tw.cells):
                continue
            if any(r.x is not None and np.hypot(r.x - px, r.y - py) < 150 for r in out):
                continue
            subtypes = Counter(tw._subtypes[i] for i in np.where(m)[0])
            peds = sum(v for k, v in subtypes.items() if k in ("commuter", "student", "tourist", "office"))
            options = ["subthz", "small"] if peds >= 0.6 * sum(subtypes.values()) else ["small", "macro"]
            best = None
            for ctype in options:
                def add(cells, ctype=ctype):
                    from .ran.cells import Cell
                    ct = CELL_TYPES[ctype]
                    cells.append(Cell(self._next_tmp_id(), ct, px, py, tw._rooftop_height(ctype, px, py), "candidate"))
                alt = self.what_if(add, around=(px, py))
                delta = self._delta(base, alt)
                value = delta["servedMbps"] / (CELL_TYPES[ctype].capex / 1000)
                if delta["servedMbps"] > 40 and (best is None or value > best[2]):
                    best = (ctype, delta, value)
            if not best:
                continue
            ctype, delta, value = best
            ct = CELL_TYPES[ctype]
            zone = tw.insights.zone_label_at(px, py)
            who = ", ".join(f"{n} {SUBTYPE_WORDS.get(k, k)}" for k, n in subtypes.most_common(2))
            out.append(Recommendation(
                0, f"add:{gx}:{gy}", "capacity",
                f"Deploy a {ct.label} in {zone} at {self._corner(px, py)}",
                f"{amount / 1000:.2f} Gbps of demand is unserved around here ({who} worst hit). Re-simulating the "
                f"current crowd with a {ct.band} site added: {delta['servedMbps']:+.0f} Mbps served city-wide "
                f"(it also offloads congested neighbours), {delta['powerW']:+.0f} W.",
                {"type": "add_cell", "cellType": ctype, "x": round(px, 1), "y": round(py, 1)},
                delta, ct.capex, px, py, priority=min(100, delta["servedMbps"] / 20) + value,
            ))
        return out

    def _faults(self, base: dict) -> list[Recommendation]:
        tw = self.twin
        out = []
        healing = next(a for a in tw.agents if a.key == "healing")
        mlb = next(a for a in tw.agents if a.key == "mlb")
        for c in tw.cells:
            if c.failed:
                def fix(cells, cid=c.cid):
                    for x in cells:
                        if x.cid == cid:
                            x.failed = False
                delta = self._delta(base, self.what_if(fix))
                out.append(Recommendation(
                    0, f"repair:{c.cid}", "fault", f"Dispatch an emergency repair to {c.name}",
                    f"{c.name} has been down for {c.failed_for:.0f} s. Restoring it now recovers "
                    f"{delta['servedMbps']:+.0f} Mbps.",
                    {"type": "repair", "cellId": c.cid}, delta, 5_000, c.x, c.y, priority=80 + delta["servedMbps"] / 50))
                if not healing.enabled:
                    out.append(Recommendation(
                        0, "agent:healing", "automation", "Turn on the Self-Healing rApp",
                        "A site is down and nobody is compensating: Self-Healing boosts neighbours and dispatches crews automatically.",
                        {"type": "enable_agent", "agent": "healing"}, {}, 0, priority=70))
        congested = [c for c in tw.cells if c.active and c.prb_util > 0.92]
        if congested and not mlb.enabled:
            out.append(Recommendation(
                0, "agent:mlb", "automation", "Turn on the Load Balancer xApp",
                f"{len(congested)} cells are above 92% PRB load while neighbours have headroom.",
                {"type": "enable_agent", "agent": "mlb"}, {}, 0, priority=50))
        return out

    def _energy(self, base: dict) -> list[Recommendation]:
        tw = self.twin
        energy = next(a for a in tw.agents if a.key == "energy")
        out = []
        idle = [c for c in tw.cells if c.active and c.ctype.key != "macro"
                and len(c.history_util) >= 20 and max(c.history_util[-20:]) < 0.05]
        if energy.enabled:
            if len(idle) >= 2 and tw.intent != "green" and tw.kpis.get("trafficLevel", 1) < 0.35:
                watts = sum(c.ctype.p0_w - c.ctype.psleep_w for c in idle)
                out.append(Recommendation(
                    0, "intent:green", "policy", "Switch operator intent to Energy first",
                    f"Traffic is low and {len(idle)} capacity cells are idle; up to {watts:.0f} W can be saved.",
                    {"type": "set_intent", "intent": "green"}, {"powerW": -round(watts, 1)}, 0, priority=30))
            return out
        for c in idle[:3]:
            def nap(cells, cid=c.cid):
                for x in cells:
                    if x.cid == cid:
                        x.sleeping = True
            delta = self._delta(base, self.what_if(nap))
            if delta["servedMbps"] > -10:
                out.append(Recommendation(
                    0, f"sleep:{c.cid}", "energy", f"Put {c.name} to sleep",
                    f"{c.name} has carried under 5% load for the last 20 s. Sleeping it saves {-delta['powerW']:.0f} W "
                    f"for {delta['servedMbps']:+.0f} Mbps served.",
                    {"type": "sleep_cell", "cellId": c.cid}, delta, 0, c.x, c.y, priority=20 - delta["powerW"] / 10))
        for c in tw.cells:
            if c.sleeping and tw.demand_near(c) > 0.15 * c.capacity_mbps():
                def wake(cells, cid=c.cid):
                    for x in cells:
                        if x.cid == cid:
                            x.sleeping = False
                delta = self._delta(base, self.what_if(wake))
                if delta["servedMbps"] > 30:
                    out.append(Recommendation(
                        0, f"wake:{c.cid}", "capacity", f"Wake up {c.name}",
                        f"Demand around the sleeping {c.name} has picked up; waking it serves {delta['servedMbps']:+.0f} Mbps more.",
                        {"type": "wake_cell", "cellId": c.cid}, delta, 0, c.x, c.y, priority=40 + delta["servedMbps"] / 50))
        return out

    def _policy(self) -> list[Recommendation]:
        tw = self.twin
        k = tw.kpis
        if not k:
            return []
        out = []
        recent = [h["urllcSla"] for h in list(tw.history)[-15:]]
        urllc = float(np.mean(recent)) if recent else k["urllcSla"]
        if urllc < 0.85 and tw.intent != "performance":
            out.append(Recommendation(
                0, "intent:performance", "policy", "Switch operator intent to Max performance",
                f"Only {urllc:.0%} of URLLC links meet their latency target; a 3 ms A1 target makes "
                "Slice Assurance reserve more PRBs for critical traffic.",
                {"type": "set_intent", "intent": "performance"}, {}, 0, priority=45))
        slicing = next(a for a in tw.agents if a.key == "slicing")
        if urllc < 0.9 and not slicing.enabled:
            out.append(Recommendation(
                0, "agent:slicing", "automation", "Turn on the Slice Assurance xApp",
                "URLLC users are missing their latency target and slice quotas are frozen.",
                {"type": "enable_agent", "agent": "slicing"}, {}, 0, priority=60))
        return out

    # ---------------------------------------------------------------- actions
    def _measure(self, x: float | None, y: float | None) -> dict:
        tw = self.twin
        out = {"happiness": tw.insights.happiness, "served": float(tw._thr.sum()), "power": tw.kpis.get("powerKw", 0) * 1000}
        if x is not None and len(tw._xy):
            m = np.hypot(tw._xy[:, 0] - x, tw._xy[:, 1] - y) < NEARBY
            out["near"] = float(tw._thr[m].sum())
        return out

    def apply(self, rec_id: int, override: bool = False) -> Recommendation:
        tw = self.twin
        rec = next((r for r in self.recs.values() if r.id == rec_id), None)
        if rec is None or rec.status != "open":
            raise KeyError(rec_id)
        if tw.lab is not None:
            tw.lab.check_boundary(rec.action, override)
        rec.baseline = self._measure(rec.x, rec.y)
        result = apply_action(tw, rec.action)
        if rec.action["type"] == "add_cell":
            rec.outcome = f"Deployed {result.name}; measuring impact…"
        rec.status = "applied"
        rec.applied_at = tw.t
        if tw.lab is not None:
            tw.lab.record_applied(rec.action, rec.title, override)
        tw.insights.post(f"Advisor recommendation applied: {rec.title}" + (" (override, below required evidence)" if override else ""),
                         "warn" if override else "good")
        return rec

    def dismiss(self, rec_id: int) -> None:
        rec = next((r for r in self.recs.values() if r.id == rec_id), None)
        if rec is None:
            raise KeyError(rec_id)
        rec.status = "dismissed"
        self.suppressed[rec.key] = self.twin.t + 120
        del self.recs[rec.key]
        self.history.appendleft(rec)

    def _outcomes(self) -> None:
        tw = self.twin
        for key, r in list(self.recs.items()):
            if r.status != "applied" or r.applied_at is None or tw.t - r.applied_at < OUTCOME_DELAY:
                continue
            now = self._measure(r.x, r.y)
            parts = []
            if "near" in now and "near" in r.baseline:
                parts.append(f"served nearby {now['near'] - r.baseline['near']:+.0f} Mbps")
            parts.append(f"city throughput {(now['served'] - r.baseline['served']) / 1000:+.2f} Gbps")
            parts.append(f"power {now['power'] - r.baseline['power']:+.0f} W")
            parts.append(f"happiness {now['happiness'] - r.baseline['happiness']:+.1f}")
            predicted = r.impact.get("servedMbps")
            r.outcome = "After 30 s: " + ", ".join(parts) + (f" (predicted {predicted:+.0f} Mbps)" if predicted else "")
            r.status = "done"
            del self.recs[key]
            self.history.appendleft(r)
            self.suppressed[key] = tw.t + 60

    # ---------------------------------------------------------------- language
    def _narrate(self, r: Recommendation) -> None:
        llm = self.twin.llm
        if not llm.available():
            return
        prompt = (f"Explain to the operator why this recommendation matters and the trade-off, in 2 sentences.\n"
                  f"Recommendation: {r.title}\nFacts: {r.detail}\nPredicted impact: {r.impact}\nCost: ${r.cost}\n"
                  f"City clock {self.twin.clock_str()}, profile {self.twin.profile_key}.")
        llm.submit(prompt, lambda text, r=r: setattr(r, "narrative", text), max_tokens=90,
                   wanted=lambda r=r: r.status == "open" and self.recs.get(r.key) is r)

    def context(self) -> str:
        tw = self.twin
        k = tw.kpis
        lines = [
            f"Clock {tw.clock_str()}, traffic profile {tw.profile_key}, operator intent {tw.intent}.",
            f"City: {k.get('throughputGbps', 0):.2f} of {k.get('demandGbps', 0):.2f} Gbps served, eMBB SLA "
            f"{k.get('embbSla', 0):.0%}, URLLC SLA {k.get('urllcSla', 0):.0%}, power {k.get('powerKw', 0):.2f} kW, "
            f"happiness {tw.insights.happiness:.0f}/100, {k.get('cellsActive', 0)} cells on, {k.get('cellsSleeping', 0)} asleep, "
            f"{k.get('cellsFailed', 0)} down.",
        ]
        for z in tw.insights.zone_kpis:
            lines.append(f"Zone {z['label']}: {z['active']} active users, {z['satisfaction']:.0%} served, "
                         f"URLLC SLA {z['urllcSla']:.0%}, happiness {z['happiness']:.0f}.")
        for a in tw.insights.alerts_json()[:3]:
            lines.append(f"Alert ({a['severity']}): {a['title']} - {a['detail']}.")
        for r in sorted((r for r in self.recs.values() if r.status == "open"), key=lambda r: -r.priority)[:3]:
            gain = f" Predicted {r.impact['servedMbps']:+.0f} Mbps served." if r.impact.get("servedMbps") else ""
            lines.append(f"Open recommendation: {r.title}.{gain}")
        for d in list(tw.decisions)[:3]:
            lines.append(f"Agent {d.agent} at {d.clock}: {d.action} on {d.target} ({d.reason}).")
        return "\n".join(lines)

    def fallback_answer(self) -> str:
        tw = self.twin
        alerts = tw.insights.alerts_json()
        recs = sorted((r for r in self.recs.values() if r.status == "open"), key=lambda r: -r.priority)
        parts = [f"Happiness is {tw.insights.happiness:.0f}/100 with {tw.kpis.get('satisfaction', 1):.0%} of demand served."]
        parts.append(f"Top issue: {alerts[0]['title']} ({alerts[0]['detail']})." if alerts else "No active alerts.")
        if recs:
            parts.append(f"Best next step: {recs[0].title}.")
        return " ".join(parts)

    def to_json(self) -> dict:
        open_recs = sorted((r for r in self.recs.values() if r.status in ("open", "applied")), key=lambda r: (r.status != "open", -r.priority))
        lab = self.twin.lab

        def out(r: Recommendation) -> dict:
            d = r.to_json()
            d["evidence"] = lab.evidence_for(r.action) if lab is not None else None
            return d

        return {"open": [out(r) for r in open_recs], "history": [r.to_json() for r in self.history]}
