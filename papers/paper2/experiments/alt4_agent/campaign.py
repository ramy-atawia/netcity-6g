"""Run Paper 2 Alternative 4 conditions A / B / C (S1, 50 seeds)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from .proposer import PROPOSAL_BUDGET, Proposer
from .twin import AnalyticalTwin, load_freeze, merge_scenario

ROOT = Path(__file__).resolve().parent
FREEZE = load_freeze()


def _seed_for(run_idx: int) -> int:
    return int(FREEZE["seed_base"]) + int(run_idx)


def _score_proposals(
    twin: AnalyticalTwin,
    proposals: list[dict],
) -> list[dict[str, Any]]:
    """Full twin evaluate (true q) for every proposal."""
    rows = []
    for i, x in enumerate(proposals):
        ev = twin.evaluate(x, use_q_tilde=False)
        rows.append({"idx": i, "x": x, "ev": ev})
    return rows


def _condition_a(rows: list[dict]) -> dict[str, Any]:
    """A: filter / search by technical constraints only."""
    valid = [r for r in rows if not r["ev"].get("invalid")]
    accepted = [r for r in valid if r["ev"]["tech_feasible"]]
    n = max(len(valid), 1)
    if not accepted:
        return {
            "cash_fail_share": 1.0,
            "rate_fail_share": 1.0,
            "accepted_share": 0.0,
            "n_accepted": 0,
            "n_valid": len(valid),
        }
    cash_fail = sum(1 for r in accepted if not r["ev"]["cash_feasible"]) / len(accepted)
    rate_fail = sum(1 for r in accepted if not r["ev"]["tech_feasible"]) / len(accepted)
    return {
        "cash_fail_share": float(cash_fail),
        "rate_fail_share": float(rate_fail),
        "accepted_share": float(len(accepted) / n),
        "n_accepted": len(accepted),
        "n_valid": len(valid),
    }


def _condition_b(twin: AnalyticalTwin, proposals: list[dict], rows_true: list[dict]) -> dict[str, Any]:
    """B: filter by cash + fixed q̃; rate failure scored under true F_tech."""
    proxy_ok = []
    valid = 0
    for i, x in enumerate(proposals):
        prox = twin.evaluate_condition_b_proxy(x)
        if prox.get("invalid"):
            continue
        valid += 1
        if prox["cash_feasible"]:
            proxy_ok.append(rows_true[i])
    n = max(valid, 1)
    if not proxy_ok:
        return {
            "cash_fail_share": 1.0,
            "rate_fail_share": 1.0,
            "accepted_share": 0.0,
            "n_accepted": 0,
            "n_valid": valid,
        }
    # Post-hoc: true cash and true rate on B-accepted plans.
    cash_fail = sum(1 for r in proxy_ok if not r["ev"]["cash_feasible"]) / len(proxy_ok)
    rate_fail = sum(1 for r in proxy_ok if not r["ev"]["tech_feasible"]) / len(proxy_ok)
    return {
        "cash_fail_share": float(cash_fail),
        "rate_fail_share": float(rate_fail),
        "accepted_share": float(len(proxy_ok) / n),
        "n_accepted": len(proxy_ok),
        "n_valid": valid,
    }


def _condition_c(rows: list[dict]) -> dict[str, Any]:
    """C: joint feasibility; invalid proposals counted separately."""
    invalid = [r for r in rows if r["ev"].get("invalid")]
    valid = [r for r in rows if not r["ev"].get("invalid")]
    accepted = [r for r in valid if r["ev"]["jointly_feasible"]]
    n_all = max(len(rows), 1)
    n_valid = max(len(valid), 1)
    if not accepted:
        cash_fail = 0.0
        rate_fail = 0.0
    else:
        cash_fail = sum(1 for r in accepted if not r["ev"]["cash_feasible"]) / len(accepted)
        rate_fail = sum(1 for r in accepted if not r["ev"]["tech_feasible"]) / len(accepted)
    return {
        "cash_fail_share": float(cash_fail),
        "rate_fail_share": float(rate_fail),
        "accepted_share": float(len(accepted) / n_valid),
        "n_accepted": len(accepted),
        "n_valid": len(valid),
        "invalid_proposal_share": float(len(invalid) / n_all),
        "n_invalid": len(invalid),
    }


def run_one(seed: int, scenario: str = "S1_short_list") -> dict[str, Any]:
    cfg = merge_scenario(FREEZE, scenario)
    twin = AnalyticalTwin(cfg, seed=seed)
    proposer = Proposer(twin, seed=seed, budget=PROPOSAL_BUDGET)
    proposals = proposer.propose_all()
    rows = _score_proposals(twin, proposals)
    a = _condition_a(rows)
    b = _condition_b(twin, proposals, rows)
    c = _condition_c(rows)
    return {
        "seed": seed,
        "proposer_mode": proposer.mode,
        "proposal_budget": PROPOSAL_BUDGET,
        "A": a,
        "B": b,
        "C": c,
        "invalid_proposal_share": c["invalid_proposal_share"],
    }


def _mean(xs: list[float]) -> float:
    return float(round(float(np.mean(xs)), 6)) if xs else 0.0


def _sem(xs: list[float]) -> float:
    if len(xs) < 2:
        return 0.0
    return float(round(float(np.std(xs, ddof=1) / np.sqrt(len(xs))), 6))


def aggregate(runs: list[dict[str, Any]]) -> dict[str, Any]:
    conditions = {}
    band_ok = True
    mean_band = float(FREEZE["mean_band"])
    for cond in ("A", "B", "C"):
        cash = [r[cond]["cash_fail_share"] for r in runs]
        rate = [r[cond]["rate_fail_share"] for r in runs]
        acc = [r[cond]["accepted_share"] for r in runs]
        conditions[cond] = {
            "cash_fail_share": _mean(cash),
            "rate_fail_share": _mean(rate),
            "accepted_share": _mean(acc),
            "sem": {
                "cash_fail_share": _sem(cash),
                "rate_fail_share": _sem(rate),
                "accepted_share": _sem(acc),
            },
        }
        for series in (cash, rate, acc):
            if _sem(series) > mean_band:
                band_ok = False

    inv = [r["invalid_proposal_share"] for r in runs]
    return {
        "alt": "4",
        "scenario": "S1_short_list",
        "n_runs": len(runs),
        "conditions": {
            "A": {
                "cash_fail_share": conditions["A"]["cash_fail_share"],
                "rate_fail_share": conditions["A"]["rate_fail_share"],
                "accepted_share": conditions["A"]["accepted_share"],
            },
            "B": {
                "cash_fail_share": conditions["B"]["cash_fail_share"],
                "rate_fail_share": conditions["B"]["rate_fail_share"],
                "accepted_share": conditions["B"]["accepted_share"],
            },
            "C": {
                "cash_fail_share": conditions["C"]["cash_fail_share"],
                "rate_fail_share": conditions["C"]["rate_fail_share"],
                "accepted_share": conditions["C"]["accepted_share"],
            },
        },
        "within_1pct_band": bool(band_ok),
        "invalid_proposal_share": _mean(inv),
        "notes": (
            f"alt4 proposer+twin; budget={PROPOSAL_BUDGET}/run; "
            f"mode=heuristic_random; invalid_proposal_share={_mean(inv):.4f}; "
            f"SEM detail in diagnostics"
        ),
        "diagnostics": {
            "proposal_budget": PROPOSAL_BUDGET,
            "q_tilde": AnalyticalTwin.Q_TILDE,
            "sem": {c: conditions[c]["sem"] for c in ("A", "B", "C")},
            "invalid_proposal_share_sem": _sem(inv),
            "mean_band": mean_band,
        },
    }


def run_campaign(
    n_runs: int | None = None,
    scenario: str = "S1_short_list",
    out_path: Path | None = None,
) -> dict[str, Any]:
    n = int(n_runs or FREEZE["n_runs"])
    runs = [run_one(_seed_for(i), scenario=scenario) for i in range(n)]
    summary = aggregate(runs)
    summary["runs"] = runs
    path = out_path or (ROOT / "results.json")
    slim = {k: v for k, v in summary.items() if k != "runs"}
    path.write_text(json.dumps(slim, indent=2) + "\n")
    return slim


if __name__ == "__main__":
    result = run_campaign()
    print(json.dumps(result, indent=2))
