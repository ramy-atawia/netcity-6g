"""E2: which simulator runs should train the world model? Compare acquisition rules by world-model error.

Each fold holds out one scenario (a distribution shift: its situations are not in training). Labels cost one
rollout each. 'disagreement' ranks radio-only candidates by how far the world model is from the cheap
frozen-crowd re-solve (the lab's second fidelity), then simulates the biggest disagreements.
"""

from __future__ import annotations

import math

import numpy as np

from twin.lab import WorldModel

from .tables import SCENARIOS, truth_of

LABEL_STEPS = (4, 8, 16, 32)


def _pool(tables, radio_only):
    out = []
    for t in tables:
        for c in t["candidates"]:
            if radio_only and c["snapshot"] is None:
                continue
            out.append(c)
    return out


def _rmse(wm: WorldModel, held: list[dict]) -> float:
    return math.sqrt(float(np.mean([(wm.predict(np.array(c["phi"]))[0] - truth_of(c)) ** 2 for c in held])))


def run_strategy(strategy: str, pool: list[dict], held: list[dict], rng: np.random.Generator) -> dict[int, float]:
    wm = WorldModel()
    left = list(range(len(pool)))
    curve = {}
    for k in range(1, max(LABEL_STEPS) + 1):
        if not left:
            break
        if strategy == "random":
            j = int(rng.choice(left))
        elif strategy == "uncertainty":
            j = max(left, key=lambda i: wm.predict(np.array(pool[i]["phi"]))[1])
        elif strategy == "disagreement":
            j = max(left, key=lambda i: abs((pool[i]["snapshot"] or 0.0) - wm.predict(np.array(pool[i]["phi"]))[0]))
        else:
            raise ValueError(strategy)
        left.remove(j)
        c = pool[j]
        wm.observe(np.array(c["phi"]), float(c["pool"][int(rng.integers(len(c["pool"])))]))
        if k in LABEL_STEPS:
            curve[k] = _rmse(wm, held)
    return curve


def run_e2(tables: list[dict], reps: int = 20, seed: int = 0) -> dict:
    res: dict[str, dict] = {}
    for radio_only in (True, False):
        strategies = ["random", "uncertainty"] + (["disagreement"] if radio_only else [])
        acc = {s: {k: [] for k in LABEL_STEPS} for s in strategies}
        zero = []
        for si, scen in enumerate(SCENARIOS):
            held = _pool([t for t in tables if t["scenario"] == scen], radio_only)
            train = _pool([t for t in tables if t["scenario"] != scen], radio_only)
            if len(held) < 3 or len(train) < max(LABEL_STEPS):
                continue
            zero.append(math.sqrt(float(np.mean([truth_of(c) ** 2 for c in held]))))
            for s in strategies:
                for rep in range(reps):
                    curve = run_strategy(s, train, held, np.random.default_rng([seed, si, rep]))
                    for k, v in curve.items():
                        acc[s][k].append(v)
        res["radio-only" if radio_only else "all"] = {
            "predictZeroRmse": float(np.mean(zero)) if zero else None,
            "rmse": {s: {str(k): float(np.mean(v)) if v else None for k, v in d.items()} for s, d in acc.items()},
            "se": {s: {str(k): float(np.std(v, ddof=1) / math.sqrt(len(v))) if len(v) > 1 else None for k, v in d.items()} for s, d in acc.items()}}
    return res
