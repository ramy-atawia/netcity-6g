"""A / B / C / C-flat on the pinned twin. Alt5 confirms analytical search on the slot map."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .model import Twin


def load_cfg(path: Path, scenario: str) -> dict:
    cfg = json.loads(path.read_text())
    over = cfg.get("scenario_overrides", {}).get(scenario, {})
    merged = json.loads(json.dumps(cfg))
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key].update(value)
        else:
            merged[key] = value
    merged["scenario"] = scenario
    return merged


def _mean_sem(values: list[float]) -> tuple[float, float, bool]:
    arr = np.asarray(values, dtype=float)
    mean = float(arr.mean())
    sem = float(arr.std(ddof=1) / np.sqrt(len(arr))) if len(arr) > 1 else 0.0
    if abs(mean) < 1e-12:
        ok = sem < 1e-12
    else:
        ok = (sem / abs(mean)) <= 0.01
    return mean, sem, ok


def _pack(mask_search: np.ndarray, tech: np.ndarray, cash: np.ndarray, q, k, e, m, slot, churn) -> dict:
    n = len(mask_search)
    acc = mask_search
    n_acc = int(acc.sum())
    if n_acc == 0:
        return {
            "accepted_share": 0.0,
            "cash_fail_share": 0.0,
            "rate_fail_share": 0.0,
            "slot_fail_mean": 0.0,
            "mean_q": 0.0,
            "mean_K_H": 0.0,
            "mean_energy_j": 0.0,
            "mean_M_H": 0.0,
            "mean_churn": 0.0,
            "n_accepted": 0,
            "n_candidates": n,
        }
    return {
        "accepted_share": n_acc / n,
        "cash_fail_share": float((~cash[acc]).mean()),
        "rate_fail_share": float((~tech[acc]).mean()),
        "slot_fail_mean": float(slot[acc].mean()),
        "mean_q": float(q[acc].mean()),
        "mean_K_H": float(k[acc].mean()),
        "mean_energy_j": float(e[acc].mean()),
        "mean_M_H": float(m[acc].mean()),
        "mean_churn": float(churn[acc].mean()),
        "n_accepted": n_acc,
        "n_candidates": n,
    }


def _alt4_from_high(high: dict, n: int, seed: int, budget: int) -> dict:
    """Heuristic proposer: a seeded subset of the same grid, scored on the slot map."""
    rng = np.random.default_rng(seed + 17)
    pick = rng.choice(n, size=min(budget, n), replace=False)
    chosen = np.zeros(n, dtype=bool)
    chosen[pick] = True

    def sub(mask_full: np.ndarray) -> np.ndarray:
        return mask_full & chosen

    a = sub(high["tech_ok"])
    b = sub(high["cash_ok_blind"])
    c = sub(high["tech_ok"] & high["cash_ok"])
    packed = {
        "A": _pack(a, high["tech_ok"], high["cash_ok"], high["q_mean"], high["k_h"], high["e_tot"], high["m_h"], high["slot_fail"], high["churn_sum"]),
        "B": _pack(b, high["tech_ok"], high["cash_ok"], high["q_mean"], high["k_h"], high["e_tot"], high["m_h"], high["slot_fail"], high["churn_sum"]),
        "C": _pack(c, high["tech_ok"], high["cash_ok"], high["q_mean"], high["k_h"], high["e_tot"], high["m_h"], high["slot_fail"], high["churn_sum"]),
    }
    for cond, mask in (("A", a), ("B", b), ("C", c)):
        packed[cond]["accepted_share"] = float(mask.sum() / len(pick))
        packed[cond]["n_candidates"] = int(len(pick))
        packed[cond]["invalid_proposal_share"] = 0.0
    return packed


def score_seed(twin: Twin, seed: int, budget: int) -> dict:
    low = twin.evaluate(seed, "analytical")
    high = twin.evaluate(seed, "slot")
    # Search sets.
    a_low = low["tech_ok"]
    b_low = low["cash_ok_blind"]
    c_low = low["tech_ok"] & low["cash_ok"]
    a_high = high["tech_ok"]
    b_high = high["cash_ok_blind"]
    c_high = high["tech_ok"] & high["cash_ok"]
    # C-flat is tech-only on the slot map (cash audited after).
    out = {
        "alt1": {
            "A": _pack(a_low, low["tech_ok"], low["cash_ok"], low["q_mean"], low["k_h"], low["e_tot"], low["m_h"], low["slot_fail"], low["churn_sum"]),
            "B": _pack(b_low, low["tech_ok"], low["cash_ok"], low["q_mean"], low["k_h"], low["e_tot"], low["m_h"], low["slot_fail"], low["churn_sum"]),
            "C": _pack(c_low, low["tech_ok"], low["cash_ok"], low["q_mean"], low["k_h"], low["e_tot"], low["m_h"], low["slot_fail"], low["churn_sum"]),
        },
        "alt3": {
            "A": _pack(a_high, high["tech_ok"], high["cash_ok"], high["q_mean"], high["k_h"], high["e_tot"], high["m_h"], high["slot_fail"], high["churn_sum"]),
            "B": _pack(b_high, high["tech_ok"], high["cash_ok"], high["q_mean"], high["k_h"], high["e_tot"], high["m_h"], high["slot_fail"], high["churn_sum"]),
            "C": _pack(c_high, high["tech_ok"], high["cash_ok"], high["q_mean"], high["k_h"], high["e_tot"], high["m_h"], high["slot_fail"], high["churn_sum"]),
            "C-flat": _pack(a_high, high["tech_ok"], high["cash_ok"], high["q_mean"], high["k_h"], high["e_tot"], high["m_h"], high["slot_fail"], high["churn_sum"]),
        },
        "alt5": {
            # Search on analytical. Fail shares and means use the slot map on that accepted set.
            "A": _pack(a_low, high["tech_ok"], high["cash_ok"], high["q_mean"], high["k_h"], high["e_tot"], high["m_h"], high["slot_fail"], high["churn_sum"]),
            "B": _pack(b_low, high["tech_ok"], high["cash_ok"], high["q_mean"], high["k_h"], high["e_tot"], high["m_h"], high["slot_fail"], high["churn_sum"]),
            "C": _pack(c_low, high["tech_ok"], high["cash_ok"], high["q_mean"], high["k_h"], high["e_tot"], high["m_h"], high["slot_fail"], high["churn_sum"]),
        },
    }
    # Confirmed accept share: search set that also passes the slot joint test.
    for cond, mask in (("A", a_low), ("B", b_low), ("C", c_low)):
        both = mask & high["tech_ok"] & high["cash_ok"]
        out["alt5"][cond]["confirmed_accept_share"] = float(both.mean())
        out["alt5"][cond]["confirm_flip_share"] = float((mask & ~(high["tech_ok"] & high["cash_ok"])).sum() / max(int(mask.sum()), 1))
    out["alt4"] = _alt4_from_high(high, twin.n, seed, budget)
    return out


def run_scenario(freeze_path: Path, scenario: str, n_runs: int, seed_base: int) -> dict:
    cfg = load_cfg(freeze_path, scenario)
    twin = Twin(cfg)
    keys = {
        "alt1": ["A", "B", "C"],
        "alt3": ["A", "B", "C", "C-flat"],
        "alt4": ["A", "B", "C"],
        "alt5": ["A", "B", "C"],
    }
    rows: dict[str, dict[str, list]] = {alt: {c: [] for c in conds} for alt, conds in keys.items()}
    budget = int(cfg["proposal_budget"])
    for i in range(n_runs):
        seed = seed_base + i
        scored = score_seed(twin, seed, budget)
        for alt in keys:
            for cond in keys[alt]:
                rows[alt][cond].append(scored[alt][cond])
    return {"scenario": scenario, "n_runs": n_runs, "n_candidates": twin.n, "alts": _aggregate(rows)}


def _aggregate(rows: dict) -> dict:
    metric_keys = [
        "accepted_share",
        "cash_fail_share",
        "rate_fail_share",
        "slot_fail_mean",
        "mean_q",
        "mean_K_H",
        "mean_energy_j",
        "mean_M_H",
        "mean_churn",
        "confirmed_accept_share",
        "confirm_flip_share",
        "invalid_proposal_share",
    ]
    out = {}
    for alt, conds in rows.items():
        out[alt] = {}
        band_ok = True
        conditional = {
            "cash_fail_share",
            "rate_fail_share",
            "slot_fail_mean",
            "mean_q",
            "mean_K_H",
            "mean_energy_j",
            "mean_M_H",
            "mean_churn",
            "confirmed_accept_share",
            "confirm_flip_share",
            "invalid_proposal_share",
        }
        for cond, samples in conds.items():
            block = {}
            active = [s for s in samples if s.get("n_accepted", 0) > 0]
            block["n_seeds_accepted"] = len(active)
            for key in metric_keys:
                if key not in samples[0]:
                    continue
                pool = active if key in conditional else samples
                if not pool:
                    block[key] = None
                    block[key + "_sem"] = None
                    continue
                mean, sem, ok = _mean_sem([s[key] for s in pool])
                block[key] = mean
                block[key + "_sem"] = sem
                if key in ("accepted_share", "cash_fail_share", "rate_fail_share", "mean_q", "mean_K_H"):
                    band_ok = band_ok and ok
            out[alt][cond] = block
        out[alt]["within_1pct_band"] = band_ok
        out[alt]["per_seed"] = conds
    return out
