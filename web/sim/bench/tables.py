"""Outcome tables: every candidate action of a scenario simulated as a paired rollout over many seeds.

A policy is then run against a table instead of the simulator, and is charged one unit for each
(candidate, seed) cell it reveals. Seeds POOL_SEEDS are what policies may look at; TRUTH_SEEDS are
held out and define ground truth, so a policy never grades itself on the evidence it used.
"""

from __future__ import annotations

import json
import math
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np

from twin.actions import apply_action
from twin.engine import Twin
from twin.lab import FEATURE_NAMES
from twin.missions import MISSIONS

RESULTS = Path(__file__).parent / "results"
TABLES = RESULTS / "tables"
POOL_SEEDS = (1, 2, 3, 4)
TRUTH_SEEDS = (11, 12, 13, 14, 15, 16)
SCENARIOS = ("concert", "rush", "blackout", "festival")
CITY_SEEDS = (7, 8)
LEAD_TICKS = 40


def _setup(scenario: str, city_seed: int) -> Twin:
    tw = Twin(seed=city_seed, use_sumo=False)
    tw.lab.enabled = False
    tw.missions.start(scenario)
    for _ in range(LEAD_TICKS):
        tw.tick()
    return tw


def _add_generic(tw: Twin) -> None:
    """Besides what the investigation proposes, offer the usual operator moves, so selection has real choices."""
    lab = tw.lab
    moves = [({"type": "set_intent", "intent": "performance"}, "Switch intent to Max performance"),
             ({"type": "set_intent", "intent": "green"}, "Switch intent to Energy first"),
             ({"type": "set_mobility", "hysteresisDb": 1.0, "tttS": 1.0}, "Retune handovers to 1 dB / 1 s"),
             ({"type": "set_mobility", "hysteresisDb": 4.0, "tttS": 3.0}, "Retune handovers to 4 dB / 3 s")]
    for agent in ("slicing", "mlb", "healing", "energy"):
        moves.append(({"type": "enable_agent" if not next(a for a in tw.agents if a.key == agent).enabled else "disable_agent",
                       "agent": agent}, f"Toggle {agent} agent"))
    idle = sorted((c for c in tw.cells if c.ctype.key != "macro" and c.active and not c.sleeping and not c.failed),
                  key=lambda c: c.prb_util)
    moves += [({"type": "sleep_cell", "cellId": c.cid}, f"Put {c.name} to sleep") for c in idle[:2]]
    moves += [({"type": "wake_cell", "cellId": c.cid}, f"Wake up {c.name}") for c in tw.cells if c.sleeping][:2]
    moves += [({"type": "repair", "cellId": c.cid}, f"Repair {c.name}") for c in tw.cells if c.failed][:2]
    for act, label in moves:
        try:
            lab.propose(act, label, "operator")
        except (ValueError, KeyError):
            pass


def _paired(lab, anchor: Twin, cand, seed: int, focus) -> float:
    base, alt = anchor.fork(seed), anchor.fork(seed)
    apply_action(alt, cand.action)
    horizon, warmup = cand.horizon
    mb, ma = [], []
    for i in range(horizon):
        base.tick()
        alt.tick()
        if i >= warmup:
            mb.append(lab._metrics(base, focus))
            ma.append(lab._metrics(alt, focus))
    b = {k: float(np.mean([m[k] for m in mb])) for k in mb[0]}
    a = {k: float(np.mean([m[k] for m in ma])) for k in ma[0]}
    return float(lab._objective({k: a[k] - b[k] for k in b}, cand.capex))


def build_table(args: tuple[str, int]) -> Path:
    scenario, city_seed = args
    path = TABLES / f"{scenario}-{city_seed}.json"
    if path.exists():
        return path
    t0 = time.time()
    tw = _setup(scenario, city_seed)
    lab = tw.lab
    lab._investigate()
    inv = lab.investigation
    focus = inv.focus_zone if inv else None
    _add_generic(tw)
    anchor = tw.fork()
    cands = []
    for c in sorted(lab.candidates.values(), key=lambda c: c.id):
        pool = [_paired(lab, anchor, c, s, focus) for s in POOL_SEEDS]
        truth = [_paired(lab, anchor, c, s, focus) for s in TRUTH_SEEDS]
        snap = None
        if c.action["type"] in ("add_cell", "sleep_cell", "wake_cell", "repair"):
            from twin.actions import mutate_cells

            base = tw.advisor.what_if()
            alt = tw.advisor.what_if(lambda cells, c=c: mutate_cells(tw, c.action, cells, -50))
            d = max(base["demand"], 1e-9)
            snap = lab._objective({"satisfaction": (alt["served"] - base["served"]) / d, "urllcSla": 0.0, "embbSla": 0.0,
                                   "powerW": alt["power"] - base["power"], "rlfPerMin": 0.0,
                                   "focus": (alt["served"] - base["served"]) / d}, c.capex)
        cands.append({"id": c.id, "label": c.label, "type": c.action["type"], "hypothesis": c.hypothesis, "capex": c.capex,
                      "phi": [float(v) for v in c.phi], "pool": pool, "truth": truth, "snapshot": snap})
    table = {"scenario": scenario, "citySeed": city_seed, "features": FEATURE_NAMES, "poolSeeds": POOL_SEEDS,
             "truthSeeds": TRUTH_SEEDS, "problem": inv.title if inv else None,
             "hypotheses": [{"key": h.key, "label": h.label} for h in inv.hypotheses] if inv else [],
             "buildSeconds": round(time.time() - t0, 1), "candidates": cands}
    path.write_text(json.dumps(table))
    return path


def build_all(workers: int = 4) -> list[Path]:
    TABLES.mkdir(parents=True, exist_ok=True)
    jobs = [(s, cs) for s in SCENARIOS for cs in CITY_SEEDS]
    with Pool(workers) as p:
        return p.map(build_table, jobs, chunksize=1)


def load_tables() -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted(TABLES.glob("*.json"))]


def truth_of(c: dict) -> float:
    return float(np.mean(c["truth"]))


def best_truth(table: dict) -> float:
    return max(0.0, max(truth_of(c) for c in table["candidates"]))


if __name__ == "__main__":
    for p in build_all(int(sys.argv[1]) if len(sys.argv) > 1 else 4):
        print(p.name)
