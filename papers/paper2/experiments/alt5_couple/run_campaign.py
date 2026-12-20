#!/usr/bin/env python3
"""Paper 2 Alternative 5 — multi-fidelity couple campaign (S1).

Search A/B/C on the analytical (low) twin; confirm every returned plan on the
denser TR 38.901-style (high) twin for H1/H2 post-checks. Record confirmation
flips (accepted on low, fail on high).
"""

from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path
from typing import Any

import numpy as np

from .campaign import apply_scenario, build_world, load_freeze, seed_for_run
from .solvers import search_condition
from .twin import simulate_horizon

ROOT = Path(__file__).resolve().parent
CONDITIONS = ("A", "B", "C")


def _shares(flags: list[bool]) -> float:
    return float(np.mean(np.asarray(flags, dtype=float))) if flags else 0.0


def _within_band(values: list[float], band: float) -> bool:
    """True if the sample mean of each metric is stable within `band` (SEM)."""
    if not values:
        return True
    arr = np.asarray(values, dtype=float)
    mean = float(arr.mean())
    if abs(mean) < 1e-12:
        return float(arr.std(ddof=1)) <= band if len(arr) > 1 else True
    sem = float(arr.std(ddof=1) / math.sqrt(len(arr))) if len(arr) > 1 else 0.0
    return sem <= band


def run_one(
    world,
    condition: str,
    run_idx: int,
    cfg: dict[str, Any],
) -> dict[str, Any]:
    seed = seed_for_run(cfg, run_idx)
    # Distinct streams for search vs confirm noise.
    search_seed = seed
    confirm_seed = seed + 10_000

    searched = search_condition(world, condition, seed=search_seed)  # type: ignore[arg-type]
    plan = searched["plan"]
    low = searched["search_result"]

    # Re-evaluate the returned plan on low without B's q_override so joint
    # acceptance on the search twin uses the true analytical radio map.
    low_eval = simulate_horizon(world, plan, fidelity="low", seed=search_seed, q_override=None)

    # Confirmation on high-fidelity twin (true radio + same cash model).
    high = simulate_horizon(world, plan, fidelity="high", seed=confirm_seed, q_override=None)

    # Condition-specific acceptance on the search twin (H3 / solver criterion):
    # A accepts on tech, B on cash under q_tilde, C on joint.
    if condition == "A":
        cond_accept_low = not bool(low_eval["rate_fail"])
    elif condition == "B":
        cond_accept_low = not bool(low["cash_fail"])  # search roll under q_tilde
    else:
        cond_accept_low = bool(low_eval["accepted"])

    accepted_low_joint = bool(low_eval["accepted"])
    accepted_high_joint = bool(high["accepted"])
    # Confirmation flip: jointly accepted on low, not jointly accepted on high.
    flip = accepted_low_joint and (not accepted_high_joint)

    return {
        "run": run_idx,
        "seed": seed,
        "condition": condition,
        "plan": plan,
        "low": {
            "cash_fail": bool(low_eval["cash_fail"]),
            "rate_fail": bool(low_eval["rate_fail"]),
            "accepted_joint": accepted_low_joint,
            "accepted_condition": bool(cond_accept_low),
            "final_cash": low_eval["final_cash"],
            "final_subscribers": low_eval["final_subscribers"],
            "search_cash_fail": bool(low["cash_fail"]),
            "search_rate_fail": bool(low["rate_fail"]),
        },
        "high": {
            "cash_fail": bool(high["cash_fail"]),
            "rate_fail": bool(high["rate_fail"]),
            "accepted": accepted_high_joint,  # joint on confirm twin (table Accepted)
            "final_cash": high["final_cash"],
            "final_subscribers": high["final_subscribers"],
        },
        "confirm_flip": flip,
    }


def aggregate(runs: list[dict[str, Any]], cfg: dict[str, Any]) -> dict[str, Any]:
    """Aggregate confirmation-twin H1/H2 metrics + confirm-flip share."""
    band = float(cfg["mean_band"])
    conditions: dict[str, Any] = {}
    all_within = True
    flips = []

    for cond in CONDITIONS:
        subset = [r for r in runs if r["condition"] == cond]
        cash = [r["high"]["cash_fail"] for r in subset]
        rate = [r["high"]["rate_fail"] for r in subset]
        acc = [r["high"]["accepted"] for r in subset]
        flip = [r["confirm_flip"] for r in subset]
        flips.extend(flip)

        cash_share = _shares(cash)
        rate_share = _shares(rate)
        acc_share = _shares(acc)
        flip_share = _shares(flip)

        conditions[cond] = {
            "cash_fail_share": cash_share,
            "rate_fail_share": rate_share,
            "accepted_share": acc_share,
            "confirm_flip_share": flip_share,
        }
        all_within = (
            all_within
            and _within_band([float(x) for x in cash], band)
            and _within_band([float(x) for x in rate], band)
            and _within_band([float(x) for x in acc], band)
        )

    return {
        "conditions": conditions,
        "confirm_flip_share": _shares(flips),
        "within_1pct_band": all_within,
    }


def run_campaign(
    scenario: str = "S1_short_list",
    n_runs: int | None = None,
    out_dir: Path | None = None,
) -> dict[str, Any]:
    freeze = load_freeze()
    cfg = apply_scenario(freeze, scenario)
    if n_runs is not None:
        cfg["n_runs"] = int(n_runs)
    world = build_world(cfg)
    n = int(cfg["n_runs"])

    t0 = time.time()
    runs: list[dict[str, Any]] = []
    for i in range(n):
        for cond in CONDITIONS:
            runs.append(run_one(world, cond, i, cfg))
        if (i + 1) % 10 == 0 or i == 0:
            elapsed = time.time() - t0
            print(f"[alt5] completed run {i + 1}/{n} ({elapsed:.1f}s)", flush=True)

    agg = aggregate(runs, cfg)
    result = {
        "alt": "alt5_couple",
        "scenario": scenario,
        "n_runs": n,
        "conditions": {
            cond: {
                "cash_fail_share": agg["conditions"][cond]["cash_fail_share"],
                "rate_fail_share": agg["conditions"][cond]["rate_fail_share"],
                "accepted_share": agg["conditions"][cond]["accepted_share"],
            }
            for cond in CONDITIONS
        },
        "confirm_flip_share": agg["confirm_flip_share"],
        "confirm_flip_share_by_condition": {
            cond: agg["conditions"][cond]["confirm_flip_share"] for cond in CONDITIONS
        },
        "within_1pct_band": agg["within_1pct_band"],
        "notes": (
            "Search on analytical twin (closed-form PL, Shannon, EARTH-style); "
            "confirm every returned plan on denser TR 38.901-style map with LOS/NLOS "
            "probability, shadowing, and interference. Metrics are high-fidelity "
            "post-checks. confirm_flip_share = accepted on low but fail on high. "
            "No SUMO mobility; fidelity gap vs letter Alt2 documented in NOTES.md."
        ),
        "runtime_s": time.time() - t0,
        "seed_base": int(cfg["seed_base"]),
        "runs": runs,
    }

    out = out_dir or ROOT
    out.mkdir(parents=True, exist_ok=True)
    # Full dump (with per-run detail) and freeze-schema summary.
    (out / "results_full.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    summary = {k: result[k] for k in (
        "alt", "scenario", "n_runs", "conditions", "within_1pct_band", "notes"
    )}
    summary["confirm_flip_share"] = result["confirm_flip_share"]
    summary["confirm_flip_share_by_condition"] = result["confirm_flip_share_by_condition"]
    summary["runtime_s"] = result["runtime_s"]
    (out / "results.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", default="S1_short_list")
    parser.add_argument("--n-runs", type=int, default=None, help="Override freeze n_runs")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    result = run_campaign(scenario=args.scenario, n_runs=args.n_runs, out_dir=args.out)
    print(json.dumps({
        "conditions": result["conditions"],
        "confirm_flip_share": result["confirm_flip_share"],
        "confirm_flip_share_by_condition": result["confirm_flip_share_by_condition"],
        "within_1pct_band": result["within_1pct_band"],
        "runtime_s": result["runtime_s"],
    }, indent=2))


if __name__ == "__main__":
    main()
