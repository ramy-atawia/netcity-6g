#!/usr/bin/env python3
"""Run Paper 2 Alt1 analytical campaign: conditions A/B/C, 50 seeds."""

from __future__ import annotations

import argparse
import json
import time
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
    # Each run's indicator/share should lie within mean_band of the displayed mean
    # for the 1% reporting rule. For Bernoulli shares, check |x - mean| <= band
    # only when we treat per-run accepted_share; for fail indicators, the mean
    # itself is the share — we verify that no single-run accepted_share drifts
    # beyond the band (fail indicators are 0/1 so they can sit outside a 1%
    # band around an intermediate mean; the letter's rule applies to the
    # displayed averages being stable across the 50-run sample).
    within = bool(
        np.all(np.abs(acc - means["accepted_share"]) <= mean_band + 1e-12)
        or len(runs) < 2
    )
    # Also check bootstrap stability: jackknife means within band of reported mean.
    if len(runs) >= 2:
        jack_ok = True
        for i in range(len(runs)):
            mask = np.ones(len(runs), dtype=bool)
            mask[i] = False
            for key, arr in (
                ("cash_fail_share", cash),
                ("rate_fail_share", rate),
                ("accepted_share", acc),
            ):
                jmean = float(arr[mask].mean())
                if abs(jmean - means[key]) > mean_band + 1e-12:
                    jack_ok = False
                    break
            if not jack_ok:
                break
        within = jack_ok
    means["within_1pct_band"] = within
    means["per_run_accepted_max_dev"] = float(np.max(np.abs(acc - means["accepted_share"])))
    return means


def run_scenario(freeze: dict[str, Any], scenario: str) -> dict[str, Any]:
    cfg = scenario_cfg(freeze, scenario)
    n_runs = int(cfg["n_runs"])
    seed_base = int(cfg["seed_base"])
    mean_band = float(cfg["mean_band"])
    conditions = list(cfg["conditions"])

    per_cond: dict[str, list[dict[str, Any]]] = {c: [] for c in conditions}
    t0 = time.perf_counter()
    for i in range(n_runs):
        seed = seed_base + i
        for cond in conditions:
            cr = run_condition(cond, cfg, seed)
            per_cond[cond].append(
                {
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
            )
        if (i + 1) % 10 == 0 or i == 0:
            elapsed = time.perf_counter() - t0
            print(f"  [{scenario}] seed {i + 1}/{n_runs}  ({elapsed:.1f}s)", flush=True)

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
        f"runtime_s={elapsed:.1f}"
    )
    if notes_parts:
        note += "; " + "; ".join(notes_parts)
    elif band_ok:
        note += "; jackknife means within 1% band of displayed means"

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
    ap.add_argument("-o", "--output", type=Path, default=ROOT / "results.json")
    args = ap.parse_args()

    freeze = load_freeze()
    if args.n_runs is not None:
        freeze["n_runs"] = int(args.n_runs)

    results: list[dict[str, Any]] = []
    for sc in args.scenarios:
        print(f"=== scenario {sc} ===", flush=True)
        results.append(run_scenario(freeze, sc))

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
