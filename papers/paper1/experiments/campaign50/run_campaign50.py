#!/usr/bin/env python3
"""50-run pico campaign for Paper 1 conditions A, B, and C.

Reuses the Fu/Wang 60 GHz pico twin math from ../pico_s0.py.
No LLM is available in this environment, so condition B uses a seeded
heuristic proposer (documented in NOTES.md). Condition C keeps the fixed
agent specification from the pilot and searches it with SLSQP.
"""

from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
PILOT = ROOT.parent
sys.path.insert(0, str(PILOT))

from pico_s0 import (  # noqa: E402
    P_LEVELS,
    evaluate,
    make_trace,
    run_a,
    run_c,
    spectrum_pairs,
)

N_SEEDS = 50
SEEDS = list(range(N_SEEDS))
OUT_JSON = ROOT / "results.json"
N_B_PROPOSALS = 5


def heuristic_proposals(seed: int) -> list[dict]:
    """Seeded heuristic proposer for condition B (no LLM).

    Mimics a language-model shortlist: five power/spectrum pairs chosen from
    the discrete grid without seeing NDT scores. Far-slice preference and a
    mid/high power bias come from the link-budget reasoning in the pilot, but
    the concrete shortlist is deterministic in the seed.
    """
    rng = np.random.default_rng(10_000 + seed)
    pairs = spectrum_pairs()
    # Prefer splits that give the far slice (slice 1) at least as many quanta.
    far_favored = [(k0, k1) for k0, k1 in pairs if k1 >= k0 and (k0 + k1) > 0]
    if not far_favored:
        far_favored = pairs
    proposals: list[dict] = []
    used: set[tuple[float, int, int]] = set()
    # Always include one reasoned anchor near the pilot's B5, then diversify.
    anchors = [
        (0.80, 1, 3),
        (0.55, 1, 3),
        (1.00, 2, 2),
    ]
    for i, (power, k0, k1) in enumerate(anchors):
        key = (round(power, 6), k0, k1)
        if key in used:
            continue
        used.add(key)
        proposals.append(
            {
                "name": f"H{i + 1} seed{seed} anchor",
                "power_w": float(power),
                "k0": float(k0),
                "k1": float(k1),
            }
        )
    while len(proposals) < N_B_PROPOSALS:
        power = float(rng.choice(P_LEVELS))
        k0, k1 = far_favored[int(rng.integers(0, len(far_favored)))]
        key = (round(power, 6), int(k0), int(k1))
        if key in used:
            # Fall back to any unused grid point.
            power = float(rng.choice(P_LEVELS))
            k0, k1 = pairs[int(rng.integers(0, len(pairs)))]
            key = (round(power, 6), int(k0), int(k1))
            if key in used:
                continue
        used.add(key)
        proposals.append(
            {
                "name": f"H{len(proposals) + 1} seed{seed} heuristic",
                "power_w": power,
                "k0": float(k0),
                "k1": float(k1),
            }
        )
    return proposals


def run_b_heuristic(trace: dict, seed: int) -> tuple[list[dict], dict, int]:
    proposals = heuristic_proposals(seed)
    rows: list[dict] = []
    for proposal in proposals:
        row = evaluate(proposal["power_w"], proposal["k0"], proposal["k1"], trace)
        row["option"] = "B"
        row["name"] = proposal["name"]
        rows.append(row)
    feasible = [row for row in rows if row["feasible"]]
    if feasible:
        chosen = min(feasible, key=lambda row: row["J"])
    else:
        chosen = min(rows, key=lambda row: (row["p_loss"], row["J"]))
    chosen = dict(chosen)
    chosen["chosen"] = True
    return rows, chosen, len(rows)


def pack(row: dict | None) -> dict | None:
    if row is None:
        return None
    out = dict(row)
    for key, value in list(out.items()):
        if isinstance(value, float) and not math.isfinite(value):
            out[key] = None
    return out


def summarize_metric(values: list[float]) -> dict:
    arr = np.asarray(values, dtype=float)
    finite = arr[np.isfinite(arr)]
    if finite.size == 0:
        return {
            "mean": None,
            "std": None,
            "sem": None,
            "n": 0,
            "rel_sem": None,
            "within_1pct_of_mean": False,
            "note": "no finite samples",
        }
    mean = float(np.mean(finite))
    std = float(np.std(finite, ddof=1)) if finite.size > 1 else 0.0
    sem = std / math.sqrt(finite.size)
    if mean == 0.0:
        rel_sem = 0.0 if sem == 0.0 else math.inf
        within = sem == 0.0
    else:
        rel_sem = abs(sem / mean)
        # Letter claim: average of 50 runs is within 1% of the displayed mean.
        # We treat that as relative SEM <= 1%.
        within = bool(rel_sem <= 0.01)
    return {
        "mean": mean,
        "std": std,
        "sem": sem,
        "n": int(finite.size),
        "rel_sem": rel_sem if math.isfinite(rel_sem) else None,
        "within_1pct_of_mean": within,
    }


def condition_summary(runs: list[dict]) -> dict:
    objectives = [r["objective"] for r in runs]
    violations = [1.0 if r["constraint_violation"] else 0.0 for r in runs]
    times = [r["elapsed_s"] for r in runs]
    return {
        "n_runs": len(runs),
        "mean_objective": summarize_metric(objectives),
        "constraint_violation_share": summarize_metric(violations),
        "elapsed_s": summarize_metric(times),
        "n_feasible": int(sum(not r["constraint_violation"] for r in runs)),
        "mean_ndt_calls": float(np.mean([r["ndt_calls"] for r in runs])),
    }


def run_one_seed(seed: int) -> dict:
    trace = make_trace(seed)

    t0 = time.perf_counter()
    a_rows, a_best, a_least_loss, a_calls = run_a(trace)
    a_elapsed = time.perf_counter() - t0
    a_pick = a_best if a_best is not None else a_least_loss

    t0 = time.perf_counter()
    b_rows, b_chosen, b_calls = run_b_heuristic(trace, seed)
    b_elapsed = time.perf_counter() - t0

    t0 = time.perf_counter()
    c_row, c_calls = run_c(trace)
    c_elapsed = time.perf_counter() - t0

    return {
        "seed": seed,
        "A": {
            "objective": float(a_pick["J"]),
            "constraint_violation": not bool(a_pick["feasible"]),
            "elapsed_s": a_elapsed,
            "ndt_calls": int(a_calls),
            "n_feasible_on_grid": int(sum(r["feasible"] for r in a_rows)),
            "chosen": pack(a_pick),
        },
        "B": {
            "objective": float(b_chosen["J"]),
            "constraint_violation": not bool(b_chosen["feasible"]),
            "elapsed_s": b_elapsed,
            "ndt_calls": int(b_calls),
            "chosen": pack(b_chosen),
            "proposals": [pack(r) for r in b_rows],
        },
        "C": {
            "objective": float(c_row["J"]),
            "constraint_violation": not bool(c_row["feasible"]),
            "elapsed_s": c_elapsed,
            "ndt_calls": int(c_calls),
            "chosen": pack(c_row),
        },
    }


def main() -> None:
    assert len(P_LEVELS) * len(spectrum_pairs()) == 75
    runs = [run_one_seed(seed) for seed in SEEDS]

    summary = {
        "scenario": {
            "cell": "one 6G pico, 60 GHz, 100 m",
            "source": "papers/paper1/experiments/pico_s0.py",
            "citation": "Fu and Wang, arXiv:2403.03492",
            "users": 4,
            "grid_size": 75,
            "n_seeds": N_SEEDS,
            "seeds": SEEDS,
            "note": (
                "50-run campaign. Letter TBD tables are not filled. "
                "Condition B used a seeded heuristic proposer because no LLM "
                "was available in this environment."
            ),
        },
        "conditions": {
            "A": "exhaustive 75-point grid on high-fidelity twin; pick best feasible else least loss",
            "B": (
                "seeded heuristic proposer (no LLM): five discrete proposals "
                "scored at high fidelity; keep best feasible else least loss"
            ),
            "C": (
                "fixed agent specification from the pilot (power + far-slice "
                "share continuous); SLSQP from five starts; one confirmation"
            ),
        },
        "within_1pct_rule": (
            "A metric mean is marked within_1pct_of_mean when "
            "rel_sem = SEM/|mean| <= 0.01 over the 50 seeds."
        ),
        "A": condition_summary([r["A"] for r in runs]),
        "B": condition_summary([r["B"] for r in runs]),
        "C": condition_summary([r["C"] for r in runs]),
        "runs": runs,
    }

    OUT_JSON.write_text(json.dumps(summary, indent=2) + "\n")
    print(
        json.dumps(
            {
                "wrote": str(OUT_JSON),
                "A": summary["A"],
                "B": summary["B"],
                "C": summary["C"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
