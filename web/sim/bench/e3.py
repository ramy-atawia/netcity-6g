"""E3: falsification. Which search strategy finds real SLA-breaking scenarios for a fixed simulation budget?

Each method reports one "worst scenario". Its robustness is then re-measured on held-out seeds, so a
low-fidelity artefact scores as a false alarm. Budget is counted in simulated ticks.
"""

from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from twin import falsify as F
from twin.engine import Twin

OUT = Path(__file__).parent / "results"
TRUTH_SEEDS = (31, 32, 33, 34, 35)
ACTIONS = {"do nothing": None, "green intent": {"type": "set_intent", "intent": "green"}}
CITY_SEEDS = (7, 8)
METHODS = ("hand-picked", "random-high", "low-only", "guided multi-fidelity")


def anchor_for(city_seed: int) -> Twin:
    tw = Twin(seed=city_seed, use_sumo=False)
    tw.lab.enabled = False
    tw.clock = (tw.clock // 86400) * 86400 + 10.5 * 3600
    for _ in range(40):
        tw.tick()
    return tw.fork()


def truth(anchor, action, sc) -> float:
    return float(np.mean([F._run(F.rollout(anchor, action, sc, s, F.HIGH_HORIZON, F.HIGH_WARMUP)) for s in TRUTH_SEEDS]))


def run_methods(anchor, action, rng_seed: int) -> dict[str, dict]:
    high_cost = len(F.HIGH_SEEDS) * F.HIGH_HORIZON
    n_low, confirm = 24, 3
    budget = n_low * F.LOW_HORIZON + confirm * high_cost
    out = {}

    scs = F.HAND_PICKED
    vals = [(F.robustness_high(anchor, action, s), s) for s in scs]
    out["hand-picked"] = {"pick": min(vals, key=lambda v: v[0])[1], "cost": len(scs) * high_cost, "claimed": min(v[0] for v in vals)}

    rng = np.random.default_rng(rng_seed)
    n = max(1, budget // high_cost)
    vals = [(F.robustness_high(anchor, action, s), s) for s in (F.sample(rng) for _ in range(n))]
    out["random-high"] = {"pick": min(vals, key=lambda v: v[0])[1], "cost": n * high_cost, "claimed": min(v[0] for v in vals)}

    rng = np.random.default_rng(rng_seed)
    n = budget // F.LOW_HORIZON
    vals = [(F.robustness_low(anchor, action, s), s) for s in (F.sample(rng) for _ in range(n))]
    out["low-only"] = {"pick": min(vals, key=lambda v: v[0])[1], "cost": n * F.LOW_HORIZON, "claimed": min(v[0] for v in vals)}

    rng = np.random.default_rng(rng_seed)
    res = None
    for step in F.search(anchor, action, rng, n_low, confirm):
        res = step.get("result", res)
    w = res["worst"]
    out["guided multi-fidelity"] = {"pick": F.Scenario(**{k: w["scenario"][k] for k in ("surge", "fail_rank", "crowd", "storm")}),
                                    "cost": budget, "claimed": w["high"]}
    for m in out.values():
        m["truth"] = truth(anchor, action, m["pick"])
        m["pick"] = m["pick"].label()
    return out


def _job(args):
    city, aname, rep = args
    return {"city": city, "action": aname, "rep": rep, "methods": run_methods(anchor_for(city), ACTIONS[aname], rep)}


def run_e3(reps: int = 3, workers: int = 4, verbose: bool = True) -> dict:
    jobs = [(c, a, r) for c in CITY_SEEDS for a in ACTIONS for r in range(reps)]
    with ProcessPoolExecutor(workers) as ex:
        raw = list(ex.map(_job, jobs))
    summary = {}
    for m in METHODS:
        t = np.array([r["methods"][m]["truth"] for r in raw])
        claimed = np.array([r["methods"][m]["claimed"] for r in raw])
        summary[m] = {"cost": raw[0]["methods"][m]["cost"], "truthMargin": float(t.mean()),
                      "truthMarginSE": float(t.std(ddof=1) / np.sqrt(len(t))), "realViolationRate": float((t < 0).mean()),
                      "claimedViolationRate": float((claimed < 0).mean()), "n": len(t)}
        if verbose:
            print(m, {k: round(v, 3) for k, v in summary[m].items()})
    OUT.mkdir(exist_ok=True)
    (OUT / "e3.json").write_text(json.dumps({"summary": summary, "raw": raw}, indent=1))
    return summary


if __name__ == "__main__":
    run_e3()
