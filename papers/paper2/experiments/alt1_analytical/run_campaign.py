#!/usr/bin/env python3
"""Run Paper 2 Alt1 analytical campaign: conditions A/B/C, 50 seeds."""

from __future__ import annotations

import argparse
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import numpy as np

from .config import load_freeze, scenario_cfg
from .search import run_condition

ROOT = Path(__file__).resolve().parent


def _aggregate(runs: list[dict[str, Any]], mean_band: float) -> dict[str, Any]:
    cash = np.array([r["cash_fail"] for r in runs], dtype=float)
    rate = np.array([r["rate_fail"] for r in runs], dtype=float)
    acc = np.array([r["accepted_share"] for r in runs], dtype=float)
    means = {
        "cash_fail_share": float(cash.mean()),
        "rate_fail_share": float(rate.mean()),
        "accepted_share": float(acc.mean()),
    }
    # Stability rule: leave-one-out means stay within mean_band of the displayed mean.
    within = True
    if len(runs) >= 2:
        for i in range(len(runs)):
            mask = np.ones(len(runs), dtype=bool)
            mask[i] = False
            for arr, key in (
                (cash, "cash_fail_share"),
                (rate, "rate_fail_share"),
                (acc, "accepted_share"),
            ):
                jmean = float(arr[mask].mean())
                if abs(jmean - means[key]) > mean_band + 1e-12:
                    within = False
                    break
            if not within:
                break
    means["within_1pct_band"] = within
    means["per_run_accepted_max_dev"] = float(np.max(np.abs(acc - means["accepted_share"])))
    return means


def _one_seed(args: tuple[dict[str, Any], int, list[str]]) -> dict[str, Any]:
    cfg, seed, conditions = args
    out: dict[str, Any] = {"seed": seed, "conditions": {}}
    for cond in conditions:
        cr = run_condition(cond, cfg, seed)
        out["conditions"][cond] = {
            "seed": seed,
            "cash_fail": bool(cr.cash_fail),
            "rate_fail": bool(cr.rate_fail),
            "accepted_share": float(cr.accepted_share),
            "n_accepted": int(cr.n_accepted),
            "n_candidates": int(cr.n_candidates),
            "no_plan": bool(cr.no_plan),
            "chosen_cid": None if cr.chosen is None else cr.chosen.candidate.cid,
            "chosen_builds": None
            if cr.chosen is None
            else list(cr.chosen.candidate.build_ids),
        }
    return out


def run_scenario(freeze: dict[str, Any], scenario: str, workers: int | None = None) -> dict[str, Any]:
    cfg = scenario_cfg(freeze, scenario)
    n_runs = int(cfg["n_runs"])
    seed_base = int(cfg["seed_base"])
    mean_band = float(cfg["mean_band"])
    conditions = list(cfg["conditions"])
    workers = workers or min(os.cpu_count() or 2, 8)

    per_cond: dict[str, list[dict[str, Any]]] = {c: [] for c in conditions}
    t0 = time.perf_counter()
    tasks = [(cfg, seed_base + i, conditions) for i in range(n_runs)]
    done = 0
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(_one_seed, t) for t in tasks]
        for fut in as_completed(futs):
            row = fut.result()
            for cond in conditions:
                per_cond[cond].append(row["conditions"][cond])
            done += 1
            if done % 10 == 0 or done == 1:
                elapsed = time.perf_counter() - t0
                print(f"  [{scenario}] seed {done}/{n_runs}  ({elapsed:.1f}s)", flush=True)

    # Stable order by seed
    for cond in conditions:
        per_cond[cond].sort(key=lambda r: r["seed"])

    elapsed = time.perf_counter() - t0
    out_conds: dict[str, Any] = {}
    band_ok = True
    notes_parts = []
    for cond in conditions:
        agg = _aggregate(per_cond[cond], mean_band)
        out_conds[cond] = {
            "cash_fail_share": round(agg["cash_fail_share"], 6),
            "rate_fail_share": round(agg["rate_fail_share"], 6),
            "accepted_share": round(agg["accepted_share"], 6),
        }
        if not agg["within_1pct_band"]:
            band_ok = False
            notes_parts.append(
                f"{cond}: jackknife mean drifted >{mean_band:.0%} "
                f"(accepted max dev={agg['per_run_accepted_max_dev']:.4f})"
            )

    note = (
        f"alt1 analytical; scenario={scenario}; n_runs={n_runs}; "
        f"runtime_s={elapsed:.1f}; workers={workers}"
    )
    if notes_parts:
        note += "; " + "; ".join(notes_parts)
    elif band_ok:
        note += "; jackknife means within 1% band of displayed means"
    else:
        note += "; within_1pct_band=False"

    return {
        "alt": "1_analytical",
        "scenario": scenario,
        "n_runs": n_runs,
        "conditions": out_conds,
        "within_1pct_band": band_ok,
        "notes": note,
        "runtime_s": round(elapsed, 2),
        "runs": per_cond,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--scenarios",
        nargs="+",
        default=["S1_short_list"],
        help="Scenarios to run (default: S1_short_list)",
    )
    ap.add_argument("--n-runs", type=int, default=None, help="Override freeze n_runs")
    ap.add_argument("--workers", type=int, default=None, help="Process pool size")
    ap.add_argument("-o", "--output", type=Path, default=ROOT / "results.json")
    args = ap.parse_args()

    freeze = load_freeze()
    if args.n_runs is not None:
        freeze["n_runs"] = int(args.n_runs)

    results: list[dict[str, Any]] = []
    for sc in args.scenarios:
        print(f"=== scenario {sc} ===", flush=True)
        results.append(run_scenario(freeze, sc, workers=args.workers))

    # Primary schema object is the first (S1) result; extras nested under "all_scenarios".
    primary = {k: v for k, v in results[0].items() if k != "runs"}
    payload = dict(primary)
    if len(results) > 1:
        payload["all_scenarios"] = [{k: v for k, v in r.items() if k != "runs"} for r in results]
    payload["detail_runs_path"] = "results_runs.json"

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
        f.write("\n")

    # Keep per-seed detail beside the summary (not required by schema).
    detail_path = args.output.with_name("results_runs.json")
    with open(detail_path, "w", encoding="utf-8") as f:
        json.dump(
            {r["scenario"]: r.get("runs") for r in results},
            f,
            indent=2,
        )
        f.write("\n")

    print(json.dumps(payload, indent=2))
    print(f"wrote {args.output}", flush=True)


if __name__ == "__main__":
    main()
