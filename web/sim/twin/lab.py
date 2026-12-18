"""Experiment Lab: turns the twin into a place where hypotheses are tested before anything is changed.

state -> hypotheses -> experiments -> evidence -> decision

* Candidates are actions (see actions.py) proposed by the advisor, by hypotheses about the
  current problem, by an LLM planner, or by the operator.
* Each candidate climbs a fidelity ladder, cheapest first:
    surrogate  learned action-conditioned world model (instant)
    snapshot   radio + scheduler re-solved on the frozen crowd (static, no dynamics)
    rollout    a pair of forked worlds (with / without the action) run forward, same random numbers
    ensemble   several such pairs with different seeds -> mean and spread
    stress     the pair re-run under adversarial conditions (surge, site failure, crowd, handover storm)
  The next experiment is the one with the best (expected improvement + information gain) / cost.
* Every result updates a decision-confidence breakdown. An action crosses the trust boundary to the
  live network only once its confidence reaches the level its risk class requires, or by explicit
  operator override (which is logged).
* Simulator results continually re-train the surrogate; where the two disagree the surrogate loses
  trust and the lab spends simulation there.
"""

from __future__ import annotations

import itertools
import json
import math
import time
from collections import deque
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Iterator

import numpy as np

from . import falsify as fz
from .actions import (ACTION_TYPES, NEEDS_STRESS, REQUIRED_CONFIDENCE, action_key, apply_action, capex_of,
                      is_radio_only, mutate_cells)
from .ran.cells import CELL_TYPES
from .smo.agents import INTENTS

if TYPE_CHECKING:
    from .engine import Twin

HORIZON = 20          # ticks per forked rollout
WARMUP = 3            # ticks ignored at the start of a rollout (handover settling)
# Sleeping cells or changing intent forces a burst of re-attachments; judge them on the state after it.
SLOW_TYPES = {"sleep_cell", "set_intent"}
SLOW_HORIZON, SLOW_WARMUP = 40, 12
SEEDS = 3             # rollouts in an ensemble
NEARBY = 160.0
SNAPSHOT_EVERY = 30.0
TIMELINE_LEN = 12
INVESTIGATE_EVERY = 10.0
MAX_CANDIDATES = 30
VIOLATION_EPS = 0.2
LAMBDA_INFO = 1.0
STALE_S = 150.0

LEVELS = ["surrogate", "snapshot", "rollout", "ensemble", "stress"]
LEVEL_INFO = {
    "surrogate": {"label": "Learned world model", "fidelity": 0.5, "pairs": 0},
    "snapshot": {"label": "Frozen-crowd radio re-solve", "fidelity": 0.62, "pairs": 0},
    "rollout": {"label": "Forked rollout, 1 seed", "fidelity": 0.8, "pairs": 1},
    "ensemble": {"label": f"Forked rollouts, {SEEDS} seeds", "fidelity": 0.9, "pairs": SEEDS},
    "stress": {"label": "Adversarial stress battery", "fidelity": 0.95, "pairs": 4},
}
STRESS = [
    ("surge", "+40% traffic"),
    ("site_failure", "Busiest macro fails"),
    ("crowd", "Arena crowd surge"),
    ("storm", "Rush-hour handover storm"),
]
CONF_WEIGHTS = {"fidelity": 0.25, "stability": 0.25, "freshness": 0.1, "agreement": 0.15, "coverage": 0.1, "verification": 0.15}
CONF_LABELS = {
    "fidelity": "Model fidelity",
    "stability": "Result stability",
    "freshness": "Data freshness",
    "agreement": "World model vs simulator",
    "coverage": "Inside known territory",
    "verification": "Stress verification",
}
FEATURE_TYPES = ["add_small", "add_macro", "add_subthz", "sleep_cell", "wake_cell", "repair", "enable_agent",
                 "disable_agent", "intent_performance", "intent_green", "intent_balanced", "set_mobility", "combo"]
FEATURE_NAMES = (["bias", "localUnserved", "localDemandGbps", "trafficLevel", "cityUnserved", "urllcMiss", "cellsActive"]
                 + [f"is_{t}" for t in FEATURE_TYPES] + [f"{t}_x_unserved" for t in FEATURE_TYPES])


def _ftype(a: dict) -> str:
    t = a["type"]
    if t == "add_cell":
        return f"add_{a['cellType']}"
    if t == "set_intent":
        return f"intent_{a['intent']}"
    return t


# ---------------------------------------------------------------------------- world model
class WorldModel:
    """Bayesian linear regression of the objective change an action causes, given the state.

    Predictive variance gives the information-gain term for experiment selection and the
    'inside known territory' score; disagreement with the simulator is tracked per action type.
    """

    def __init__(self) -> None:
        self.dim = len(FEATURE_NAMES)
        self.X: list[np.ndarray] = []
        self.y: list[float] = []
        self.alpha = 0.5
        self.beta = 0.5
        self._A_inv = np.eye(self.dim) / self.alpha
        self._w = np.zeros(self.dim)
        self.errors: deque[tuple[str, float, float, float]] = deque(maxlen=200)  # type, pred, obs, std
        self.updates = 0

    @property
    def version(self) -> str:
        return f"wm-{self.updates}"

    def predict(self, phi: np.ndarray) -> tuple[float, float]:
        mean = float(phi @ self._w)
        var = 1.0 / self.beta + float(phi @ self._A_inv @ phi)
        return mean, math.sqrt(max(var, 1e-9))

    def novelty(self, phi: np.ndarray) -> float:
        """0 = seen this kind of situation many times, 1 = never seen anything like it."""
        if not self.X:
            return 1.0
        X = np.array(self.X)
        scale = X.std(axis=0) + 0.25
        d = np.sqrt((((X - phi) / scale) ** 2).sum(axis=1))
        return float(1 - math.exp(-np.sort(d)[: min(3, len(d))].mean() / 3))

    def observe(self, phi: np.ndarray, y: float) -> None:
        self.X.append(phi)
        self.y.append(float(y))
        if len(self.X) > 600:
            self.X.pop(0)
            self.y.pop(0)
        X = np.array(self.X)
        Y = np.array(self.y)
        for _ in range(2):
            A = self.alpha * np.eye(self.dim) + self.beta * X.T @ X
            self._A_inv = np.linalg.inv(A)
            self._w = self.beta * self._A_inv @ X.T @ Y
            resid = Y - X @ self._w
            self.beta = 1.0 / max(0.05, float(resid.var()) if len(Y) > 3 else 2.0)
        self.updates += 1

    def record_error(self, ftype: str, pred: float, obs: float, std: float) -> None:
        self.errors.append((ftype, pred, obs, std))

    def trust(self, ftype: str | None = None) -> float:
        errs = [(p, o, s) for t, p, o, s in self.errors if ftype is None or t == ftype]
        if len(errs) < 3:
            return 0.5
        within = np.mean([abs(p - o) <= 2 * s for p, o, s in errs[-20:]])
        rel = np.mean([abs(p - o) / (abs(o) + 1.0) for p, o, s in errs[-20:]])
        return float(np.clip(0.5 * within + 0.5 * math.exp(-rel), 0, 1))

    def to_json(self) -> dict:
        errs = list(self.errors)
        by_type: dict[str, list] = {}
        for t, p, o, s in errs:
            by_type.setdefault(t, []).append(abs(p - o))
        top = sorted(zip(FEATURE_NAMES, self._w), key=lambda kv: -abs(kv[1]))[:5]
        return {
            "version": self.version,
            "samples": len(self.X),
            "mae": round(float(np.mean([abs(p - o) for _, p, o, _ in errs[-30:]])), 2) if errs else None,
            "calibration": round(float(np.mean([abs(p - o) <= 2 * s for _, p, o, s in errs[-30:]])), 2) if errs else None,
            "trust": round(self.trust(), 2),
            "byType": {t: {"n": len(v), "mae": round(float(np.mean(v)), 2), "trust": round(self.trust(t), 2)} for t, v in by_type.items()},
            "topWeights": [{"feature": k, "weight": round(float(w), 2)} for k, w in top],
            "recent": [{"type": t, "predicted": round(p, 2), "observed": round(o, 2)} for t, p, o, _ in errs[-12:]],
        }


# ---------------------------------------------------------------------------- data classes
@dataclass
class Candidate:
    id: int
    key: str
    action: dict
    label: str
    source: str
    hypothesis: str | None
    capex: int
    x: float | None
    y: float | None
    created: float
    phi: np.ndarray
    prediction: dict
    results: dict = field(default_factory=dict)
    status: str = "queued"     # queued | testing | cleared | rejected | inconclusive | applied | invalid
    verdict: str = "Waiting for its first experiment"
    confidence: dict = field(default_factory=dict)
    boost: float = 0.0
    note: str | None = None
    seen: float = 0.0
    fail_reason: str | None = None
    falsify: dict | None = None
    roi: dict | None = None

    @property
    def horizon(self) -> tuple[int, int]:
        acts = self.action["actions"] if self.action["type"] == "combo" else [self.action]
        return (SLOW_HORIZON, SLOW_WARMUP) if any(a["type"] in SLOW_TYPES for a in acts) else (HORIZON, WARMUP)

    @property
    def ftype(self) -> str:
        return _ftype(self.action)

    @property
    def required(self) -> float:
        if self.action["type"] == "combo":
            return max(REQUIRED_CONFIDENCE[a["type"]] for a in self.action["actions"])
        return REQUIRED_CONFIDENCE[self.action["type"]]

    @property
    def needs_stress(self) -> bool:
        if self.action["type"] == "combo":
            return any(a["type"] in NEEDS_STRESS for a in self.action["actions"])
        return self.action["type"] in NEEDS_STRESS or self.capex >= 50_000

    def best_estimate(self) -> tuple[str, dict] | None:
        for lvl in ("ensemble", "rollout", "snapshot"):
            if lvl in self.results:
                return lvl, self.results[lvl]
        return None

    def objective(self) -> tuple[float, float, str]:
        """Current best estimate of the objective change, its uncertainty and the level it comes from."""
        est = self.best_estimate()
        if est is None:
            return self.prediction["mean"], self.prediction["std"], "surrogate"
        lvl, r = est
        return r["objective"], r["ci"], lvl

    def to_json(self) -> dict:
        obj, unc, lvl = self.objective()
        return {
            "id": self.id, "key": self.key, "label": self.label, "source": self.source, "hypothesis": self.hypothesis,
            "action": self.action, "actionLabel": ACTION_TYPES.get(self.action["type"], "Combined intervention"),
            "capex": self.capex, "x": self.x, "y": self.y, "status": self.status, "verdict": self.verdict,
            "objective": round(obj, 2), "uncertainty": round(unc, 2), "estimateLevel": lvl,
            "prediction": self.prediction, "required": self.required, "needsStress": self.needs_stress,
            "confidence": self.confidence, "note": self.note,
            "levels": {k: _result_json(v) for k, v in self.results.items()},
            "falsify": self.falsify,
            "roi": self.roi,
        }


def _result_json(r: dict) -> dict:
    return {k: v for k, v in r.items() if k not in ("phi",)}


@dataclass
class Hypothesis:
    key: str
    label: str
    description: str
    candidates: list[str] = field(default_factory=list)
    untestable: str | None = None


@dataclass
class Investigation:
    id: int
    problem_key: str
    title: str
    detail: str
    focus_zone: str | None
    focus_metric: str          # urllcSla | satisfaction
    x: float | None
    y: float | None
    opened: float
    hypotheses: list[Hypothesis]
    resolved_at: float | None = None
    conclusion: str | None = None
    combo_done: bool = False


# ---------------------------------------------------------------------------- the lab
class Lab:
    def __init__(self, twin: "Twin"):
        self.twin = twin
        twin.lab = self
        self.reset()

    def reset(self) -> None:
        self.world_model = WorldModel()
        self.candidates: dict[str, Candidate] = {}
        self.investigation: Investigation | None = None
        self.past: deque[dict] = deque(maxlen=6)
        self.timeline: deque[dict] = deque(maxlen=TIMELINE_LEN)
        self.branches: deque[dict] = deque(maxlen=4)
        self.records: deque[dict] = deque(maxlen=4000)
        self.log: deque[dict] = deque(maxlen=40)
        self.applied: list[dict] = []
        self.user_jobs: deque[tuple[str, Iterator]] = deque()
        self.job: dict | None = None
        self._job_iter: Iterator | None = None
        self.constraints: list[dict] = []
        self.ids = itertools.count(1)
        self.inv_ids = itertools.count(1)
        self.branch_ids = itertools.count(1)
        self.last_snapshot = -1e9
        self.last_investigate = -1e9
        self.enabled = True
        self.stats = {"pairs": 0, "ticks": 0, "experiments": 0, "wallMs": {k: 0.0 for k in LEVELS}, "msPerTick": 45.0,
                      "decisions": {"cleared": 0, "rejected": 0, "inconclusive": 0, "surrogateOnly": 0}}

    # ------------------------------------------------------------------ helpers
    def _metrics(self, tw: "Twin", focus: str | None) -> dict:
        k = tw.kpis
        m = {"satisfaction": k.get("satisfaction", 1.0), "urllcSla": k.get("urllcSla", 1.0), "embbSla": k.get("embbSla", 1.0),
             "powerW": k.get("powerKw", 0.0) * 1000, "rlfPerMin": k.get("rlfPerMin", 0)}
        z = next((z for z in tw.insights.zone_kpis if z["key"] == focus), None) if focus else None
        inv = self.investigation
        if z is not None and inv is not None:
            m["focus"] = z[inv.focus_metric]
        else:
            m["focus"] = m["satisfaction"]
        return m

    def _objective(self, d: dict, capex: int) -> float:
        w = INTENTS[self.twin.intent]
        return (w["w_perf"] * (d["satisfaction"] * 100 + 0.5 * d["urllcSla"] * 100 + 0.3 * d["embbSla"] * 100 + d["focus"] * 100)
                - w["w_energy"] * d["powerW"] / 150 - capex / 25_000)

    def _local(self, x: float | None, y: float | None) -> tuple[float, float]:
        tw = self.twin
        xy, demand, thr = tw._xy, tw._demand, tw._thr
        if not len(xy):
            return 0.0, 0.0
        m = np.ones(len(xy), dtype=bool) if x is None else np.hypot(xy[:, 0] - x, xy[:, 1] - y) < NEARBY
        d = float(demand[m].sum())
        return (max(0.0, d - float(thr[m].sum())) / d if d else 0.0), d / 1000

    def features(self, a: dict, x: float | None, y: float | None) -> np.ndarray:
        tw = self.twin
        k = tw.kpis
        unserved, local_d = self._local(x, y)
        onehot = np.array([1.0 if _ftype(a) == t else 0.0 for t in FEATURE_TYPES])
        base = np.array([1.0, unserved, local_d, k.get("trafficLevel", 0.5), 1 - k.get("satisfaction", 1.0),
                         1 - k.get("urllcSla", 1.0), k.get("cellsActive", 0) / 20])
        return np.concatenate([base, onehot, onehot * unserved])

    def _log(self, text: str, tone: str = "info", cand: Candidate | None = None, level: str | None = None) -> None:
        self.log.appendleft({"t": self.twin.t, "clock": self.twin.clock_str(), "text": text, "tone": tone,
                             "candidate": cand.id if cand else None, "level": level})

    # ------------------------------------------------------------------ candidates
    def propose(self, action: dict, label: str, source: str, hypothesis: str | None = None,
                x: float | None = None, y: float | None = None, note: str | None = None, boost: float = 0.0) -> Candidate | None:
        key = action_key(action)
        tw = self.twin
        cur = self.candidates.get(key)
        if cur is None and action["type"] == "add_cell":
            cur = next((c for c in self.candidates.values() if c.action["type"] == "add_cell"
                        and c.action["cellType"] == action["cellType"] and c.status != "applied"
                        and np.hypot(c.action["x"] - action["x"], c.action["y"] - action["y"]) < 70), None)
        if cur is not None:
            cur.seen = tw.t
            if hypothesis and not cur.hypothesis:
                cur.hypothesis = hypothesis
            if note:
                cur.note = note
            cur.boost = max(cur.boost, boost)
            return cur
        if not self._valid(action):
            return None
        if len(self.candidates) >= MAX_CANDIDATES:
            self._evict()
        phi = self.features(action, x, y)
        mean, std = self.world_model.predict(phi)
        c = Candidate(next(self.ids), key, action, label, source, hypothesis, capex_of(tw, action), x, y, tw.t, phi,
                      {"mean": round(mean, 2), "std": round(std, 2), "novelty": round(self.world_model.novelty(phi), 2),
                       "model": self.world_model.version},
                      seen=tw.t, note=note, boost=boost)
        self.candidates[key] = c
        self._assess(c)
        return c

    def _valid(self, a: dict) -> bool:
        tw = self.twin
        t = a["type"]
        if t == "combo":
            return all(self._valid(x) for x in a["actions"])
        if t == "add_cell":
            return len(tw.cells) < 60 and not any(np.hypot(c.x - a["x"], c.y - a["y"]) < 12 for c in tw.cells)
        if t in ("sleep_cell", "wake_cell", "repair"):
            c = tw.cell_by_id(a["cellId"])
            if c is None:
                return False
            return {"sleep_cell": c.active and not c.sleeping, "wake_cell": c.sleeping, "repair": c.failed}[t]
        if t in ("enable_agent", "disable_agent"):
            ag = next((x for x in tw.agents if x.key == a["agent"]), None)
            return ag is not None and ag.enabled != (t == "enable_agent")
        if t == "set_intent":
            return tw.intent != a["intent"]
        if t == "set_mobility":
            return (abs(tw.hyst_db - a["hysteresisDb"]) > 0.4) or (abs(tw.ttt_s - a["tttS"]) > 0.4)
        return False

    def _evict(self) -> None:
        live = {k for h in (self.investigation.hypotheses if self.investigation else []) for k in h.candidates}
        victims = sorted((c for c in self.candidates.values() if c.key not in live and c.status != "testing"),
                         key=lambda c: (c.status in ("queued", "cleared"), c.seen))
        if victims:
            del self.candidates[victims[0].key]

    def _housekeep(self) -> None:
        tw = self.twin
        live = {k for h in (self.investigation.hypotheses if self.investigation else []) for k in h.candidates}
        for key, c in list(self.candidates.items()):
            if self.job and self.job.get("candidate") == c.id:
                continue
            if c.status != "applied" and not self._valid(c.action):
                del self.candidates[key]
            elif key not in live and tw.t - c.seen > 240:
                del self.candidates[key]
            elif c.status in ("cleared", "testing", "queued", "inconclusive"):
                fresh = [r for lvl, r in c.results.items() if lvl != "snapshot"]
                if fresh and tw.t - max(r["t"] for r in fresh) > STALE_S:
                    c.results = {}
                    c.status = "queued"
                    c.verdict = "Evidence went stale; re-testing against the current state"
                self._assess(c)

    # ------------------------------------------------------------------ investigations
    def _investigate(self) -> None:
        tw = self.twin
        alerts = tw.insights.alerts_json()
        inv = self.investigation
        if inv is not None:
            still = any(a["key"] == inv.problem_key for a in alerts)
            if not still and inv.problem_key != "routine":
                inv.resolved_at = inv.resolved_at or tw.t
            if inv.problem_key == "routine" and alerts:
                inv.resolved_at = tw.t
            if inv.resolved_at is not None or tw.t - inv.opened > 300:
                self.past.appendleft(self._inv_json(inv, closed=True))
                self._log(f"Closed investigation: {inv.title}" + (f". {inv.conclusion}" if inv.conclusion else ""), "good")
                self.investigation = inv = None
        for rec in tw.advisor.recs.values():
            if rec.status == "open":
                self.propose(rec.action, rec.title, "advisor", self._hyp_for_rec(rec), rec.x, rec.y)
        if inv is None:
            problem = alerts[0] if alerts else None
            self.investigation = inv = self._open(problem)
            self._log(f"Opened investigation: {inv.title}", "warn" if problem else "info")
        self._populate(inv)

    def _hyp_for_rec(self, rec) -> str | None:
        t = rec.action["type"]
        return {"add_cell": "capacity", "wake_cell": "capacity", "repair": "fault", "sleep_cell": "energy",
                "set_intent": "slice" if rec.action.get("intent") == "performance" else "energy",
                "enable_agent": {"slicing": "slice", "mlb": "balance", "healing": "fault"}.get(rec.action.get("agent"))}.get(t)

    def _open(self, problem: dict | None) -> Investigation:
        tw = self.twin
        if problem is None:
            hyps = [Hypothesis("energy", "Energy can be saved without hurting service",
                               "Traffic varies through the day; idle capacity may be switched off."),
                    Hypothesis("capacity", "Some demand is still unserved", "Local hotspots may justify more capacity.")]
            return Investigation(next(self.inv_ids), "routine", "Routine optimisation", "No active alerts: look for savings and gains",
                                 None, "satisfaction", None, None, tw.t, hyps)
        kind = problem["kind"]
        zone = next((z for z in tw.insights.zone_kpis if z["label"] == problem["target"]), None)
        metric = "urllcSla" if kind == "sla" else "satisfaction"
        hyps = [Hypothesis("capacity", "Not enough radio capacity", "Cells near the problem run out of PRBs."),
                Hypothesis("fault", "A nearby site is down", "An outage pushes users onto distant cells."),
                Hypothesis("balance", "Load is unbalanced across cells", "Some cells are full while neighbours have headroom.")]
        if kind in ("sla", "capacity"):
            hyps.insert(1, Hypothesis("slice", "Slice quotas starve critical traffic", "URLLC does not get enough reserved PRBs."))
        if kind in ("sla", "coverage", "outage"):
            hyps.append(Hypothesis("mobility", "Handover settings drop users", "Hysteresis / time-to-trigger cause late handovers or ping-pong."))
        return Investigation(next(self.inv_ids), problem["key"], problem["title"], problem["detail"],
                             zone["key"] if zone else None, metric, problem["x"], problem["y"], tw.t, hyps)

    def _populate(self, inv: Investigation) -> None:
        tw = self.twin
        x, y = inv.x, inv.y
        for h in inv.hypotheses:
            if h.key == "combined":
                continue
            found: list[Candidate | None] = []
            if h.key == "capacity":
                for c in self.candidates.values():
                    if c.action["type"] in ("add_cell", "wake_cell") and (x is None or c.x is None or np.hypot(c.x - x, c.y - y) < 260):
                        found.append(c)
                if x is not None:
                    px, py = tw.advisor._snap(x, y)
                    for ct in ("small", "subthz"):
                        found.append(self.propose({"type": "add_cell", "cellType": ct, "x": round(px, 1), "y": round(py, 1)},
                                                  f"Deploy a {CELL_TYPES[ct].label} at {tw.advisor._corner(px, py)}", "hypothesis", "capacity", px, py))
                    for c in tw.cells:
                        if c.sleeping and np.hypot(c.x - x, c.y - y) < 300:
                            found.append(self.propose({"type": "wake_cell", "cellId": c.cid}, f"Wake up {c.name}", "hypothesis", "capacity", c.x, c.y))
            elif h.key == "slice":
                if tw.intent != "performance":
                    found.append(self.propose({"type": "set_intent", "intent": "performance"}, "Switch intent to Max performance (3 ms URLLC target)", "hypothesis", "slice"))
                found.append(self.propose({"type": "enable_agent", "agent": "slicing"}, "Turn on the Slice Assurance xApp", "hypothesis", "slice"))
            elif h.key == "fault":
                for c in tw.cells:
                    if c.failed and (x is None or np.hypot(c.x - x, c.y - y) < 450):
                        found.append(self.propose({"type": "repair", "cellId": c.cid}, f"Dispatch a repair crew to {c.name}", "hypothesis", "fault", c.x, c.y))
                if any(c.failed for c in tw.cells):
                    found.append(self.propose({"type": "enable_agent", "agent": "healing"}, "Turn on the Self-Healing rApp", "hypothesis", "fault"))
            elif h.key == "balance":
                found.append(self.propose({"type": "enable_agent", "agent": "mlb"}, "Turn on the Load Balancer xApp", "hypothesis", "balance"))
            elif h.key == "mobility":
                for hy, ttt in ((1.0, 1.0), (3.0, 2.0)):
                    found.append(self.propose({"type": "set_mobility", "hysteresisDb": hy, "tttS": ttt},
                                              f"Retune handovers to {hy:.0f} dB hysteresis / {ttt:.0f} s TTT", "hypothesis", "mobility"))
            elif h.key == "energy":
                for c in self.candidates.values():
                    if c.action["type"] == "sleep_cell" or c.action == {"type": "set_intent", "intent": "green"}:
                        found.append(c)
                if tw.intent != "green":
                    found.append(self.propose({"type": "set_intent", "intent": "green"}, "Switch intent to Energy first", "hypothesis", "energy"))
                idle = sorted((c for c in tw.cells if c.ctype.key != "macro" and c.active and not c.sleeping and not c.failed),
                              key=lambda c: c.prb_util)
                for c in idle[:3]:
                    found.append(self.propose({"type": "sleep_cell", "cellId": c.cid}, f"Put {c.name} to sleep", "hypothesis", "energy", c.x, c.y))
                # one small cell saves a few % of network power, inside rollout noise; a whole night mode does not
                quiet = [c for c in idle if c.prb_util < 0.2]
                if len(quiet) >= 2:
                    acts = ([{"type": "set_intent", "intent": "green"}] if tw.intent != "green" else []) + \
                           [{"type": "sleep_cell", "cellId": c.cid} for c in quiet]
                    found.insert(0, self.propose({"type": "combo", "actions": acts},
                                                 f"Night mode: Energy-first intent and sleep {len(quiet)} lightly loaded cells",
                                                 "hypothesis", "energy"))
            found = [c for c in found if c is not None]
            if h.key in ("capacity", "energy") and len(found) > 4:
                found = sorted(found, key=lambda c: -c.objective()[0])[:4]
            keys = [c.key for c in found if c.key in self.candidates]
            for k in keys:
                if self.candidates[k].hypothesis is None:
                    self.candidates[k].hypothesis = h.key
            h.candidates = list(dict.fromkeys(keys))
            h.untestable = None if h.candidates else "Nothing left to try: the relevant controls are already in this state"
        self._maybe_combo(inv)

    def _maybe_combo(self, inv: Investigation) -> None:
        """Once two different hypotheses each have a helpful action, test them together."""
        if inv.combo_done:
            return
        best = []
        for h in inv.hypotheses:
            cs = [self.candidates[k] for k in h.candidates if k in self.candidates and self.candidates[k].best_estimate()
                  and self.candidates[k].objective()[0] > 0.5 and self.candidates[k].action["type"] != "combo"]
            if cs:
                best.append(max(cs, key=lambda c: c.objective()[0]))
        if len(best) >= 2:
            a, b = sorted(best, key=lambda c: -c.objective()[0])[:2]
            if a.action["type"] == b.action["type"] == "add_cell":
                return
            inv.combo_done = True
            self.propose({"type": "combo", "actions": [a.action, b.action]}, f"Combined: {a.label} + {b.label}", "hypothesis",
                         "combined", a.x, a.y, boost=1.0)
            inv.hypotheses.append(Hypothesis("combined", "Both causes together", "Interaction between the two best single fixes.",
                                             [action_key({"type": "combo", "actions": [a.action, b.action]})]))

    def _posterior(self, inv: Investigation) -> list[dict]:
        out = []
        supports = []
        for h in inv.hypotheses:
            tested = [self.candidates[k] for k in h.candidates if k in self.candidates and self.candidates[k].best_estimate()]
            gains = [max(0.0, c.best_estimate()[1]["delta"]["focus"] * 100) for c in tested]
            supports.append(max(gains) if gains else None)
        known = [s for s in supports if s is not None]
        total = sum(known) + 0.5 * (len(supports) - len(known)) + 1e-6
        for h, s in zip(inv.hypotheses, supports):
            n_tested = sum(1 for k in h.candidates if k in self.candidates and self.candidates[k].best_estimate())
            if h.untestable and not h.candidates:
                status, post = "untestable", 0.0
            elif s is None:
                status, post = "untested", 0.5 / total
            else:
                post = s / total
                status = "supported" if s >= 1.0 and post >= 0.35 else ("refuted" if s < 0.3 and n_tested == len(h.candidates) else "weak")
            out.append({"key": h.key, "label": h.label, "description": h.description, "status": status,
                        "posterior": round(post, 3), "focusGainPts": None if s is None else round(s, 2),
                        "candidates": [self.candidates[k].id for k in h.candidates if k in self.candidates],
                        "tested": n_tested, "untestable": h.untestable})
        return out

    def _inv_json(self, inv: Investigation, closed: bool = False) -> dict:
        hyps = self._posterior(inv)
        best = max((self.candidates[k] for h in inv.hypotheses for k in h.candidates
                    if k in self.candidates and self.candidates[k].status in ("cleared", "applied")),
                   key=lambda c: c.objective()[0], default=None)
        top = max(hyps, key=lambda h: h["posterior"]) if hyps else None
        if top and top["status"] == "supported":
            inv.conclusion = f"Most likely cause: {top['label'].lower()}" + (
                f". Best evidence-backed action: {best.label} ({best.objective()[0]:+.1f} objective)" if best else "")
        return {"id": inv.id, "problem": inv.problem_key, "title": inv.title, "detail": inv.detail, "focusZone": inv.focus_zone,
                "focusMetric": inv.focus_metric, "x": inv.x, "y": inv.y, "opened": inv.opened, "clock": None,
                "resolved": inv.resolved_at is not None, "closed": closed, "conclusion": inv.conclusion, "hypotheses": hyps}

    # ------------------------------------------------------------------ confidence & verdicts
    def _assess(self, c: Candidate) -> None:
        tw = self.twin
        obj, unc, lvl = c.objective()
        comps = {}
        comps["fidelity"] = LEVEL_INFO[lvl]["fidelity"] * (tw.mobility_fidelity if lvl in ("rollout", "ensemble") else 1.0)
        if lvl == "surrogate":
            comps["stability"] = 1 / (1 + unc / max(abs(obj), 0.5))
            comps["freshness"] = 1.0
            comps["agreement"] = self.world_model.trust(c.ftype)
        else:
            r = c.results[lvl]
            comps["stability"] = 0.5 if lvl == "snapshot" else (0.55 if r["n"] < 2 else 1 / (1 + r["ci"] / max(abs(obj), 0.5)))
            comps["freshness"] = math.exp(-max(0.0, tw.t - r["t"]) / 180)
            comps["agreement"] = r.get("agreement", 0.7)
        comps["coverage"] = 1 - 0.6 * c.prediction["novelty"]
        st = c.results.get("stress")
        if st:
            comps["verification"] = st["passRate"]
        else:
            comps["verification"] = 0.6 if c.needs_stress else 0.9
        overall = math.exp(sum(CONF_WEIGHTS[k] * math.log(max(v, 1e-3)) for k, v in comps.items()))
        violations = max((r.get("violations", 0.0) for r in c.results.values()), default=0.0)
        c.confidence = {"overall": round(overall, 3), "required": c.required,
                        "components": {k: round(v, 3) for k, v in comps.items()},
                        "extrapolation": "high" if c.prediction["novelty"] > 0.6 else "medium" if c.prediction["novelty"] > 0.3 else "low",
                        "violationRisk": round(violations, 2), "level": lvl}
        if c.status in ("applied", "testing"):
            return
        sim_levels = [l for l in ("rollout", "ensemble") if l in c.results]
        if violations > VIOLATION_EPS:
            c.status, c.verdict = "rejected", f"Breaks a constraint in {violations:.0%} of simulated runs"
        elif sim_levels and obj + unc < 0.3:
            c.status, c.verdict = "rejected", f"Does not help: {obj:+.1f} ± {unc:.1f} at {LEVEL_INFO[lvl]['label'].lower()}"
        elif obj > 0 and overall >= c.required and (not c.needs_stress or (st and st["passRate"] >= 0.75)):
            surrogate_only = lvl == "surrogate"
            if c.status != "cleared":
                self.stats["decisions"]["cleared"] += 1
                if surrogate_only:
                    self.stats["decisions"]["surrogateOnly"] += 1
            c.status = "cleared"
            c.verdict = (f"Cleared on the learned world model alone ({overall:.0%} ≥ {c.required:.0%}); "
                         "the simulator agreed often enough here" if surrogate_only else
                         f"Cleared: {obj:+.1f} ± {unc:.1f} objective, confidence {overall:.0%} ≥ {c.required:.0%}")
        elif self._next_level(c) is None:
            c.status = "inconclusive"
            c.verdict = (f"Every fidelity level tried; confidence {overall:.0%} stays below {c.required:.0%}"
                         if obj > 0 else "Every level tried; no reliable gain")
        else:
            c.status = "queued"
            nxt = self._next_level(c)
            if overall >= c.required and obj > 0:
                c.verdict = f"Confidence {overall:.0%} meets {c.required:.0%}, but this action must pass the stress battery first"
            elif overall >= c.required:
                c.verdict = f"No gain shown yet ({obj:+.1f}); next: {LEVEL_INFO[nxt]['label'].lower()}"
            else:
                c.verdict = f"Needs more evidence ({overall:.0%} < {c.required:.0%}); next: {LEVEL_INFO[nxt]['label'].lower()}"

    def _next_level(self, c: Candidate) -> str | None:
        done = set(c.results)
        for lvl in ("snapshot", "rollout", "ensemble", "stress"):
            if lvl in done:
                continue
            if lvl == "snapshot" and not is_radio_only(c.action):
                continue
            if lvl == "stress" and ("ensemble" not in done or c.objective()[0] <= 0):
                return None
            return lvl
        return None

    def _score(self, c: Candidate, lvl: str) -> float:
        obj, unc, _ = c.objective()
        cost = 0.3 if lvl == "snapshot" else LEVEL_INFO[lvl]["pairs"] * 2 * c.horizon[0] / 10
        bonus = 1.0
        inv = self.investigation
        if inv is not None and c.hypothesis and any(h.key == c.hypothesis and c.key in h.candidates for h in inv.hypotheses):
            bonus = 1.6
            hyp = next(h for h in inv.hypotheses if h.key == c.hypothesis)
            if not any(self.candidates[k].best_estimate() for k in hyp.candidates if k in self.candidates):
                bonus += 0.6
        conf = c.confidence.get("overall", 0.0)
        if obj > 0 and conf >= c.required - 0.15:
            bonus *= 1.8  # close to a decision: finishing it is worth more than starting another
        return bonus * (max(0.0, obj) + LAMBDA_INFO * unc + c.boost * 3) / (cost + 1)

    def _pick(self) -> tuple[Candidate, str] | None:
        best = None
        for c in self.candidates.values():
            if c.status not in ("queued",):
                continue
            lvl = self._next_level(c)
            if lvl is None:
                continue
            s = self._score(c, lvl)
            if best is None or s > best[0]:
                best = (s, c, lvl)
        return (best[1], best[2]) if best else None

    # ------------------------------------------------------------------ experiments
    def _snapshot_level(self, c: Candidate) -> Iterator[None]:
        tw = self.twin
        t0 = time.perf_counter()
        base = tw.advisor.what_if()
        alt = tw.advisor.what_if(lambda cells: mutate_cells(tw, c.action, cells, -50))
        d = max(base["demand"], 1e-9)
        delta = {"satisfaction": (alt["served"] - base["served"]) / d, "urllcSla": 0.0, "embbSla": 0.0,
                 "powerW": alt["power"] - base["power"], "rlfPerMin": 0.0, "focus": (alt["served"] - base["served"]) / d}
        obj = self._objective(delta, c.capex)
        ms = (time.perf_counter() - t0) * 1000
        self.stats["wallMs"]["snapshot"] += ms
        c.results["snapshot"] = {"level": "snapshot", "t": tw.t, "n": 1, "objective": round(obj, 2), "ci": round(max(1.0, abs(obj) * 0.6), 2),
                                 "delta": _round(delta), "violations": 0.0, "runs": [], "wallMs": round(ms, 1),
                                 "agreement": self._agreement(c, obj, record=False)}
        self._log(f"Snapshot re-solve: {c.label} → {obj:+.1f} objective ({ms:.0f} ms)", "info", c, "snapshot")
        yield

    def _runs_for(self, lvl: str) -> list[tuple[int, str | None]]:
        if lvl == "rollout":
            return [(1, None)]
        if lvl == "ensemble":
            return [(s, None) for s in range(2, 2 + SEEDS)]
        return [(9, k) for k, _ in STRESS]

    def _stress(self, f: "Twin", kind: str, protect: dict) -> None:
        if kind == "surge":
            f.profile["vehicleDensity"] *= 1.4
            f.profile["pedDensity"] *= 1.4
        elif kind == "site_failure":
            macros = [c for c in f.cells if c.ctype.key == "macro" and c.active and c.cid != protect.get("cellId")]
            if macros:
                max(macros, key=lambda c: c.prb_util).failed = True
                f.topology_version += 1
        elif kind == "crowd":
            f._trigger("stadium")
        elif kind == "storm":
            f._trigger("rush_hour")
            f.hyst_db, f.ttt_s = 0.5, 0.5

    def _sim_level(self, c: Candidate, lvl: str) -> Iterator[None]:
        tw = self.twin
        inv = self.investigation
        focus = inv.focus_zone if inv else None
        t0 = time.perf_counter()
        anchor = tw.fork()
        runs = []
        for seed, stress in self._runs_for(lvl):
            base = anchor.fork(seed)
            alt = anchor.fork(seed)
            if stress:
                self._stress(base, stress, c.action)
                self._stress(alt, stress, c.action)
            try:
                apply_action(alt, c.action)
            except (ValueError, KeyError) as exc:
                c.fail_reason = str(exc)
                c.status, c.verdict = "rejected", f"Cannot be applied: {exc}"
                return
            mb, ma = [], []
            horizon, warmup = c.horizon
            for i in range(horizon):
                ts = time.perf_counter()
                base.tick()
                alt.tick()
                self.stats["msPerTick"] = 0.9 * self.stats["msPerTick"] + 0.1 * (time.perf_counter() - ts) * 500
                self.stats["ticks"] += 2
                if i >= warmup:
                    mb.append(self._metrics(base, focus))
                    ma.append(self._metrics(alt, focus))
                if self.job is not None:
                    self.job["progress"] = (len(runs) + (i + 1) / horizon) / len(self._runs_for(lvl))
                yield
            b = {k: float(np.mean([m[k] for m in mb])) for k in mb[0]}
            a = {k: float(np.mean([m[k] for m in ma])) for k in ma[0]}
            delta = {k: a[k] - b[k] for k in b}
            obj = self._objective(delta, c.capex)
            viol = self._violates(b, a)
            runs.append({"seed": seed, "stress": stress, "objective": round(obj, 2), "delta": _round(delta), "violation": viol,
                         "passed": (obj >= -0.5 and not viol) if stress else None, "baseline": _round(b), "outcome": _round(a)})
            self.stats["pairs"] += 1
            self._record(c, lvl, seed, stress, b, a, delta, obj)
        objs = np.array([r["objective"] for r in runs])
        n = len(objs)
        mean = float(objs.mean())
        ci = float(1.96 * objs.std(ddof=1) / math.sqrt(n)) if n > 1 else max(1.0, abs(mean) * 0.5)
        mean_delta = {k: float(np.mean([r["delta"][k] for r in runs])) for k in runs[0]["delta"]}
        ms = (time.perf_counter() - t0) * 1000
        self.stats["wallMs"][lvl] += ms
        res = {"level": lvl, "t": tw.t, "n": n, "objective": round(mean, 2), "ci": round(ci, 2), "delta": _round(mean_delta),
               "violations": round(float(np.mean([r["violation"] for r in runs])), 2), "runs": runs, "wallMs": round(ms, 1)}
        if lvl == "stress":
            res["passRate"] = round(float(np.mean([r["passed"] for r in runs])), 2)
            res["failures"] = [dict(zip(("key", "label"), s)) for s, r in zip(STRESS, runs) if not r["passed"]]
            # the stress battery verifies; it does not replace the estimate
            res["agreement"] = c.results.get("ensemble", {}).get("agreement", 0.7)
        else:
            res["agreement"] = self._agreement(c, mean, record=True)
            for r in runs:
                self.world_model.observe(c.phi, r["objective"])
        c.results[lvl] = res
        verb = "passed" if lvl != "stress" or res["passRate"] >= 0.75 else "FAILED"
        detail = (f"{res['passRate']:.0%} of stress cases passed" + (f" (fails: {', '.join(f['label'] for f in res['failures'])})" if res["failures"] else "")
                  if lvl == "stress" else f"{mean:+.1f} ± {ci:.1f} objective")
        self._log(f"{LEVEL_INFO[lvl]['label']} {verb if lvl == 'stress' else 'done'}: {c.label} → {detail} ({ms / 1000:.1f} s)",
                  "bad" if verb == "FAILED" else "info", c, lvl)

    def _violates(self, b: dict, a: dict) -> bool:
        if a["urllcSla"] < b["urllcSla"] - 0.03 or a["embbSla"] < b["embbSla"] - 0.05:
            return True
        for con in self.constraints:
            v = a.get(con["metric"])
            if v is None:
                continue
            if ("min" in con and v < con["min"] and b.get(con["metric"], 0) >= con["min"]) or \
               ("max" in con and v > con["max"] and b.get(con["metric"], 0) <= con["max"]):
                return True
        return False

    def _agreement(self, c: Candidate, observed: float, record: bool) -> float:
        p = c.prediction
        if record:
            self.world_model.record_error(c.ftype, p["mean"], observed, p["std"])
        return round(math.exp(-abs(p["mean"] - observed) / (abs(observed) + 1.0)), 3)

    def _record(self, c: Candidate, lvl: str, seed: int, stress: str | None, b: dict, a: dict, delta: dict, obj: float) -> None:
        tw = self.twin
        self.records.append({
            "t": tw.t, "clock": tw.clock_str(), "candidate": c.id, "level": lvl, "seed": seed, "stress": stress,
            "action": c.action, "state": {k: round(float(v), 4) for k, v in zip(FEATURE_NAMES[:7], c.phi[:7])},
            "baseline": _round(b), "outcome": _round(a), "delta": _round(delta), "objective": round(obj, 3),
            "prediction": {"mean": c.prediction["mean"], "std": c.prediction["std"]}, "worldModel": self.world_model.version,
            "intent": tw.intent, "mobility": tw.vehicles.engine_name, "horizon": c.horizon[0],
        })

    def _run_candidate(self, c: Candidate, lvl: str) -> Iterator[None]:
        c.status = "testing"
        c.verdict = f"Running: {LEVEL_INFO[lvl]['label'].lower()}"
        if lvl == "snapshot":
            yield from self._snapshot_level(c)
        else:
            yield from self._sim_level(c, lvl)
        self.stats["experiments"] += 1
        if c.status == "testing":
            c.status = "queued"
        before = c.status
        self._assess(c)
        if c.status != before and c.status in ("rejected", "inconclusive"):
            self.stats["decisions"][c.status] += 1
            self._log(f"{c.status.capitalize()}: {c.label}. {c.verdict}", "bad" if c.status == "rejected" else "warn", c)
        elif c.status == "cleared" and before != "cleared":
            self._log(f"Cleared for the live network: {c.label}. {c.verdict}", "good", c)
        if self.investigation:
            self._maybe_combo(self.investigation)

    # ------------------------------------------------------------------ time travel
    def _snapshot_timeline(self) -> None:
        tw = self.twin
        if tw.t - self.last_snapshot < SNAPSHOT_EVERY or not tw.kpis:
            return
        self.last_snapshot = tw.t
        self.timeline.append({"t": tw.t, "clock": tw.clock_str(), "fork": tw.fork(),
                              "kpis": {"satisfaction": tw.kpis["satisfaction"], "urllcSla": tw.kpis["urllcSla"], "powerKw": tw.kpis["powerKw"]}})

    def branch(self, index: int, action: dict | None, label: str, horizon: int = 40) -> int:
        snaps = list(self.timeline)
        if not 0 <= index < len(snaps):
            raise KeyError(index)
        snap = snaps[index]
        bid = next(self.branch_ids)
        horizon = int(max(10, min(120, horizon)))
        self.user_jobs.append((f"Branch from {snap['clock']}: {label}", self._branch_job(bid, snap, action, label, horizon)))
        self.branches.appendleft({"id": bid, "from": snap["t"], "clock": snap["clock"], "label": label, "action": action,
                                  "horizon": horizon, "status": "queued", "series": None})
        return bid

    def _branch_job(self, bid: int, snap: dict, action: dict | None, label: str, horizon: int) -> Iterator[None]:
        tw = self.twin
        rec = next(b for b in self.branches if b["id"] == bid)
        rec["status"] = "running"
        replay = snap["fork"].fork()
        alt = snap["fork"].fork()
        replay.demand_track = alt.demand_track = tw.demand_track
        if action is not None:
            try:
                apply_action(alt, action)
            except (ValueError, KeyError) as exc:
                rec["status"], rec["error"] = "failed", str(exc)
                return
        s_replay, s_alt, s_t = [], [], []
        for i in range(horizon):
            replay.tick()
            alt.tick()
            s_t.append(replay.t)
            s_replay.append(round(replay.kpis["satisfaction"], 4))
            s_alt.append(round(alt.kpis["satisfaction"], 4))
            if self.job is not None:
                self.job["progress"] = (i + 1) / horizon
            yield
        hist = {h["t"]: h["satisfaction"] for h in tw.history}
        actual = [hist.get(t) for t in s_t]
        pairs = [(a, r) for a, r in zip(actual, s_replay) if a is not None]
        matches = bool(pairs) and all(abs(a - r) < 1e-6 for a, r in pairs)
        diverged = next((t for t, a, r in zip(s_t, actual, s_replay) if a is not None and abs(a - r) >= 1e-6), None)
        rec.update(status="done", series={"t": s_t, "actual": actual, "replay": s_replay, "branch": s_alt},
                   replayMatches=matches, divergedAt=diverged,
                   delta=round(float(np.mean(s_alt) - np.mean(s_replay)) * 100, 2))
        self._log(f"Branch from {snap['clock']} ({label}): {rec['delta']:+.1f} pts satisfaction vs what happened"
                  + ("" if matches or not pairs else " — the real timeline diverged (operator or event changes)"), "info")

    # ------------------------------------------------------------------ main loop
    def work(self, budget_s: float = 0.08) -> None:
        if not self.enabled:
            return
        tw = self.twin
        deadline = time.perf_counter() + budget_s
        with tw.lock:
            if not tw.kpis:
                return
            self._snapshot_timeline()
            if tw.t - self.last_investigate >= INVESTIGATE_EVERY:
                self.last_investigate = tw.t
                self._housekeep()
                self._investigate()
            while time.perf_counter() < deadline:
                if self._job_iter is None:
                    if self.user_jobs:
                        label, it = self.user_jobs.popleft()
                        self.job = {"label": label, "level": "branch", "candidate": None, "progress": 0.0}
                        self._job_iter = it
                    else:
                        pick = self._pick()
                        if pick is None:
                            self.job = None
                            return
                        c, lvl = pick
                        self.job = {"label": c.label, "level": lvl, "candidate": c.id, "progress": 0.0}
                        self._job_iter = self._run_candidate(c, lvl)
                try:
                    next(self._job_iter)
                except StopIteration:
                    self._job_iter = None
                    self.job = None

    def drain(self, max_steps: int = 100_000) -> None:
        """Run queued experiments to completion (tests / headless use)."""
        for _ in range(max_steps):
            self.work(budget_s=10.0)
            if self.job is None and self._job_iter is None and not self.user_jobs and self._pick() is None:
                return

    # ------------------------------------------------------------------ trust boundary
    def evidence_for(self, action: dict) -> dict | None:
        c = self.candidates.get(action_key(action))
        if c is None:
            return None
        return {"candidate": c.id, "status": c.status, "verdict": c.verdict, "confidence": c.confidence,
                "objective": round(c.objective()[0], 2), "uncertainty": round(c.objective()[1], 2),
                "levels": list(c.results), "stress": c.results.get("stress", {}).get("passRate")}

    def check_boundary(self, action: dict, override: bool) -> None:
        c = self.candidates.get(action_key(action))
        if override:
            return
        if c is None:
            self.propose(action, "Operator request", "operator", boost=2.0)
            raise ValueError("No evidence yet. The lab has queued experiments for it; apply again once it clears, or override.")
        if c.status != "cleared":
            c.boost = max(c.boost, 2.0)
            conf = c.confidence.get("overall", 0)
            raise ValueError(f"Below the trust boundary: confidence {conf:.0%} vs {c.required:.0%} required. {c.verdict}.")

    def record_applied(self, action: dict, title: str, override: bool) -> None:
        tw = self.twin
        c = self.candidates.get(action_key(action))
        conf = c.confidence.get("overall", 0.0) if c else 0.0
        self.applied.append({"t": tw.t, "clock": tw.clock_str(), "title": title, "action": action, "confidence": round(conf, 3),
                             "required": c.required if c else REQUIRED_CONFIDENCE.get(action["type"], 0.7),
                             "cleared": bool(c and c.status == "cleared"), "override": override,
                             "levels": list(c.results) if c else [], "worldModel": self.world_model.version})
        if c is not None:
            c.status = "applied"
            c.verdict = "Applied to the live network" + (" by override" if override else "")
        self._log(f"Crossed the trust boundary: {title}" + (" (OVERRIDE)" if override else f" at {conf:.0%} confidence"),
                  "warn" if override else "good", c)

    def apply_candidate(self, cid: int, override: bool = False) -> dict:
        c = next((c for c in self.candidates.values() if c.id == cid), None)
        if c is None:
            raise KeyError(cid)
        if c.status == "applied":
            raise ValueError("already applied")
        self.check_boundary(c.action, override)
        eco = self.twin.economy
        if eco is not None:
            c.roi = eco.project_candidate(c)
        made = apply_action(self.twin, c.action)
        if eco is not None and c.roi is not None and c.action["type"] == "add_cell" and made.cid in eco.assets:
            eco.assets[made.cid]["projected"] = {k: c.roi[k] for k in ("netPerDay", "paybackDays", "capex")}
        self.record_applied(c.action, c.label, override)
        rec = next((r for r in self.twin.advisor.recs.values() if r.status == "open" and action_key(r.action) == c.key), None)
        if rec is not None:
            rec.status, rec.applied_at = "applied", self.twin.t
            rec.baseline = self.twin.advisor._measure(rec.x, rec.y)
        self.twin.insights.post(f"Lab action applied: {c.label}" + (" (override)" if override else ""), "warn" if override else "good")
        return c.to_json()

    def escalate(self, cid: int) -> dict:
        c = next((c for c in self.candidates.values() if c.id == cid), None)
        if c is None:
            raise KeyError(cid)
        c.boost = max(c.boost, 3.0)
        if c.status in ("inconclusive", "rejected") and self._next_level(c) is None:
            c.results = {k: v for k, v in c.results.items() if k == "snapshot"}
        if c.status != "testing":
            c.status = "queued"
        return c.to_json()

    def falsify(self, cid: int) -> dict:
        c = next((c for c in self.candidates.values() if c.id == cid), None)
        if c is None:
            raise KeyError(cid)
        if c.falsify and c.falsify.get("status") in ("queued", "running"):
            return c.to_json()
        c.falsify = {"status": "queued"}
        self.user_jobs.append((f"Stress-test: {c.label}", self._falsify_job(c)))
        return c.to_json()

    def _falsify_job(self, c: Candidate) -> Iterator[None]:
        c.falsify = {"status": "running"}
        anchor = self.twin.fork()
        rng = np.random.default_rng(int(self.twin.t) + c.id)
        res = None
        try:
            for step in fz.search(anchor, c.action, rng):
                if self.job is not None:
                    self.job["progress"] = step["progress"]
                res = step.get("result", res)
                yield
        except (ValueError, KeyError) as exc:
            c.falsify = {"status": "failed", "error": str(exc)}
            return
        c.falsify = {"status": "done", "t": self.twin.t, **res}
        w = res["worst"]
        if w and w["confirmed"]:
            self._log(f"Stress-test of {c.label}: breaks the service level under \"{w['scenario']['label']}\" "
                      f"(margin {w['high']:+.2f}, confirmed on 3 seeds)", "warn", c)
        else:
            self._log(f"Stress-test of {c.label}: no confirmed violation in {res['explored']} scenarios", "good", c)

    def plan(self, experiments: list[dict], source: str = "planner") -> list[int]:
        """Accept a plan from an LLM planner: it may only prioritise existing candidates, never act."""
        picked = []
        by_id = {c.id: c for c in self.candidates.values()}
        for e in experiments[:5]:
            c = by_id.get(e.get("id"))
            if c is None or c.status in ("applied", "rejected"):
                continue
            c.boost = max(c.boost, 2.0)
            c.note = str(e.get("why", ""))[:240] or None
            if c.status in ("cleared", "inconclusive"):
                continue
            picked.append(c.id)
        if picked:
            self._log(f"{source.capitalize()} prioritised {len(picked)} experiment(s)", "info")
        return picked

    def planner_context(self) -> str:
        inv = self.investigation
        lines = []
        if inv is not None:
            lines.append(f"Open investigation: {inv.title} ({inv.detail}).")
            for h in self._posterior(inv):
                lines.append(f"Hypothesis [{h['key']}] {h['label']}: {h['status']}, posterior {h['posterior']:.2f}.")
        for c in sorted(self.candidates.values(), key=lambda c: -c.objective()[0])[:10]:
            obj, unc, lvl = c.objective()
            lines.append(f"Candidate id={c.id} \"{c.label}\" hypothesis={c.hypothesis} status={c.status} "
                         f"objective {obj:+.1f}±{unc:.1f} from {lvl}, confidence {c.confidence.get('overall', 0):.0%} "
                         f"(needs {c.required:.0%}), capex ${c.capex}.")
        return "\n".join(lines)

    # ------------------------------------------------------------------ outputs
    def pareto(self) -> list[dict]:
        pts = []
        for c in self.candidates.values():
            est = c.best_estimate()
            if est is None:
                continue
            d = est[1]["delta"]
            pts.append({"id": c.id, "label": c.label, "status": c.status, "satPts": round(d["satisfaction"] * 100, 2),
                        "powerW": round(d["powerW"], 1), "capex": c.capex, "objective": round(c.objective()[0], 2), "level": est[0]})
        for p in pts:
            p["frontier"] = not any(
                q is not p and q["satPts"] >= p["satPts"] and q["powerW"] <= p["powerW"] and q["capex"] <= p["capex"]
                and (q["satPts"] > p["satPts"] or q["powerW"] < p["powerW"] or q["capex"] < p["capex"]) for q in pts)
        return pts

    def dataset_jsonl(self) -> str:
        return "\n".join(json.dumps(r, separators=(",", ":")) for r in self.records)

    def summary(self) -> dict:
        inv = self.investigation
        counts: dict[str, int] = {}
        for c in self.candidates.values():
            counts[c.status] = counts.get(c.status, 0) + 1
        return {"job": self.job, "investigation": inv.title if inv else None, "counts": counts,
                "worldModel": self.world_model.version, "experiments": self.stats["experiments"]}

    def to_json(self) -> dict:
        tw = self.twin
        with tw.lock:
            order = {"testing": 0, "cleared": 1, "queued": 2, "inconclusive": 3, "applied": 4, "rejected": 5}
            cands = sorted(self.candidates.values(), key=lambda c: (order.get(c.status, 9), -c.objective()[0]))
            ms_tick = self.stats["msPerTick"]
            for c in cands[:16]:
                c.roi = tw.economy.project_candidate(c) if tw.economy is not None else None
            ladder = []
            for lvl in LEVELS:
                pairs = LEVEL_INFO[lvl]["pairs"]
                ladder.append({"key": lvl, "label": LEVEL_INFO[lvl]["label"], "fidelity": LEVEL_INFO[lvl]["fidelity"],
                               "estSeconds": round(pairs * 2 * HORIZON * ms_tick / 1000, 1) if pairs else (0.0 if lvl == "surrogate" else 0.1),
                               "wallMs": round(self.stats["wallMs"][lvl])})
            return {
                "enabled": self.enabled,
                "investigation": self._inv_json(self.investigation) if self.investigation else None,
                "past": list(self.past),
                "candidates": [c.to_json() for c in cands[:16]],
                "job": self.job,
                "log": list(self.log)[:25],
                "pareto": self.pareto(),
                "worldModel": self.world_model.to_json(),
                "timeline": [{"index": i, "t": s["t"], "clock": s["clock"], "kpis": s["kpis"]} for i, s in enumerate(self.timeline)],
                "branches": list(self.branches),
                "applied": self.applied[-10:],
                "stats": {**self.stats, "records": len(self.records)},
                "ladder": ladder,
                "confidenceLabels": CONF_LABELS,
                "constraints": self.constraints,
                "horizon": HORIZON,
            }


def _round(d: dict) -> dict:
    return {k: round(float(v), 4) for k, v in d.items()}
