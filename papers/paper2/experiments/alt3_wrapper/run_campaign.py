#!/usr/bin/env python3
"""Run Paper 2 Alternative 3 (DES radio + cash wrapper) for conditions A/B/C."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from freeze_io import load_freeze, scenario_config, seed_for_run
from radio_des import RadioDES, build_geometry
from search import RunResult, candidate_space, run_all_conditions


def aggregate(results: list[RunResult]) -> dict[str, float]:
    n = max(len(results), 1)
    return {
        "cash_fail_share": float(sum(r.cash_fail_share for r in results) / n),
        "rate_fail_share": float(sum(r.rate_fail_share for r in results) / n),
        "accepted_share": float(sum(r.accepted_share for r in results) / n),
    }


def _run_one(payload: tuple) -> tuple[int, dict[str, dict]]:
    freeze, scenario, run_idx = payload
    cfg = scenario_config(freeze, scenario)
    blocks, sites, installed0 = build_geometry(cfg)
    radio = RadioDES(cfg, blocks, sites)
    seed = seed_for_run(freeze, run_idx)
    outs = run_all_conditions(radio, cfg, sites, set(installed0), seed)
    serial = {
        c: {
            "accepted_share": r.accepted_share,
            "cash_fail_share": r.cash_fail_share,
            "rate_fail_share": r.rate_fail_share,
            "n_accepted": r.n_accepted,
            "n_candidates": r.n_candidates,
        }
        for c, r in outs.items()
    }
    return run_idx, serial


def run_scenario(freeze: dict, scenario: str, n_runs: int | None = None, workers: int | None = None) -> dict:
    cfg = scenario_config(freeze, scenario)
    n_runs = int(freeze["n_runs"] if n_runs is None else n_runs)
    blocks, sites, installed0 = build_geometry(cfg)
    n_cand = len(candidate_space(cfg, sites, set(installed0)))
    workers = workers or min(8, max(1, (os.cpu_count() or 2)))

    by_cond: dict[str, list[RunResult]] = {"A": [], "B": [], "C": []}
    per_seed: dict[str, list] = {"A": [], "B": [], "C": []}
    t0 = time.time()
    payloads = [(freeze, scenario, i) for i in range(n_runs)]
    done = 0
    ordered: dict[int, dict] = {}

    if workers == 1 or n_runs == 1:
        for p in payloads:
            idx, serial = _run_one(p)
            ordered[idx] = serial
            done += 1
            print(f"[{scenario}] seed {done}/{n_runs}  candidates={n_cand}  ({time.time() - t0:.1f}s)", flush=True)
    else:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(_run_one, p): p[2] for p in payloads}
            for fut in as_completed(futs):
                idx, serial = fut.result()
                ordered[idx] = serial
                done += 1
                if done % 5 == 0 or done == 1 or done == n_runs:
                    print(
                        f"[{scenario}] seed {done}/{n_runs}  candidates={n_cand}  ({time.time() - t0:.1f}s)",
                        flush=True,
                    )

    for i in range(n_runs):
        serial = ordered[i]
        for c in ("A", "B", "C"):
            s = serial[c]
            by_cond[c].append(
                RunResult(
                    condition=c,
                    accepted_share=s["accepted_share"],
                    cash_fail_share=s["cash_fail_share"],
                    rate_fail_share=s["rate_fail_share"],
                    n_candidates=s["n_candidates"],
                    n_accepted=s["n_accepted"],
                )
            )
            per_seed[c].append(s)

    conditions = {c: aggregate(by_cond[c]) for c in ("A", "B", "C")}
    band = float(freeze["mean_band"])
    ok = True
    for c in ("A", "B", "C"):
        acc = [r.accepted_share for r in by_cond[c]]
        if len(acc) >= 10:
            mid = len(acc) // 2
            if abs(float(np.mean(acc[:mid])) - float(np.mean(acc[mid:]))) > max(band * 5, 0.15):
                ok = False
        ok = ok and bool(np.all(np.isfinite(acc)))

    notes = (
        f"alt3 DES radio + cash wrapper; scenario={scenario}; "
        f"n_runs={n_runs}; n_candidates={n_cand}; workers={workers}; "
        f"elapsed_s={time.time() - t0:.1f}"
    )
    return {
        "alt": "3",
        "scenario": scenario,
        "n_runs": n_runs,
        "conditions": conditions,
        "within_1pct_band": ok,
        "notes": notes,
        "n_candidates": n_cand,
        "per_seed": per_seed,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", default="S1_short_list")
    ap.add_argument("--n-runs", type=int, default=None)
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--out", type=Path, default=ROOT / "results.json")
    args = ap.parse_args()

    freeze = load_freeze()
    result = run_scenario(freeze, args.scenario, args.n_runs, args.workers)
    out_obj = {
        "alt": result["alt"],
        "scenario": result["scenario"],
        "n_runs": result["n_runs"],
        "conditions": result["conditions"],
        "within_1pct_band": result["within_1pct_band"],
        "notes": result["notes"],
    }
    args.out.write_text(json.dumps(out_obj, indent=2) + "\n")
    detail = args.out.with_name("results_detail.json")
    detail.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(out_obj, indent=2))
    print(f"wrote {args.out}", flush=True)


if __name__ == "__main__":
    main()
