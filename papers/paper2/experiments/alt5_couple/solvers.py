"""A / B / C search on the low-fidelity twin (Alt5 search stage)."""

from __future__ import annotations

from typing import Any, Literal

import numpy as np

from .campaign import CampaignWorld
from .twin import simulate_horizon

Condition = Literal["A", "B", "C"]


def _candidate_queue(world: CampaignWorld) -> list[str]:
    """Build order: small cells, then sub-THz, then extra macros."""
    init = set(world.initial_installed)
    rest = [s for s in world.sites if s.site_id not in init]
    order = {"small": 0, "subthz": 1, "macro": 2}
    rest.sort(key=lambda s: (order[s.kind], s.build_cost, s.site_id))
    return [s.site_id for s in rest]


def _empty_plan(horizon: int, power: float, spectrum: tuple[float, float]) -> dict[str, Any]:
    return {
        "builds": [[] for _ in range(horizon)],
        "power_frac": float(power),
        "spectrum": (float(spectrum[0]), float(spectrum[1])),
    }


def _clone_plan(plan: dict[str, Any]) -> dict[str, Any]:
    return {
        "builds": [list(b) for b in plan["builds"]],
        "power_frac": float(plan["power_frac"]),
        "spectrum": (float(plan["spectrum"][0]), float(plan["spectrum"][1])),
    }


def _mean_q(res: dict[str, Any]) -> float:
    return float(np.mean([d["q"] for d in res["days"]]))


def _min_cash(res: dict[str, Any]) -> float:
    return float(min(d["cash_next"] for d in res["days"]))


def search_condition(
    world: CampaignWorld,
    condition: Condition,
    *,
    seed: int,
) -> dict[str, Any]:
    """Greedy multi-day search under A, B, or C on the analytical twin."""
    cfg = world.cfg
    horizon = int(cfg["horizon_days"])
    powers = [float(p) for p in cfg["power_levels"]]
    splits = [tuple(map(float, s)) for s in cfg["spectrum_splits"]]
    queue = _candidate_queue(world)
    q_min = float(cfg["caps"]["q_min"])

    # Condition B: fixed served-demand score independent of TR 38.901 / interference.
    q_tilde = 0.5 * (q_min + 1.0)

    def eval_plan(plan: dict[str, Any], for_search: bool = True) -> dict[str, Any]:
        q_ov = q_tilde if (condition == "B" and for_search) else None
        return simulate_horizon(
            world, plan, fidelity="low", seed=seed, q_override=q_ov
        )

    # --- seed: best power × spectrum with no builds ---
    best_plan = _empty_plan(horizon, powers[-1], splits[0])
    best_res = eval_plan(best_plan)
    best_key = None

    def better(res: dict[str, Any], plan: dict[str, Any]) -> bool:
        nonlocal best_key, best_plan, best_res
        if condition == "A":
            # Maximize mean q; break ties with fewer rate failures / higher power utility.
            key = (_mean_q(res), -float(res["rate_fail"]), _mean_q(res))
        elif condition == "B":
            # Cash-feasible under q_tilde; maximize terminal cash.
            if res["cash_fail"]:
                return False
            key = (1, _min_cash(res), -sum(len(b) for b in plan["builds"]))
        else:
            # Joint: prefer feasible; then cash then q.
            feas = int(not res["cash_fail"] and not res["rate_fail"])
            key = (feas, _min_cash(res), _mean_q(res))
        if best_key is None or key > best_key:
            best_key = key
            best_plan = _clone_plan(plan)
            best_res = res
            return True
        return False

    best_key = None
    for power in powers:
        for spectrum in splits:
            plan = _empty_plan(horizon, power, spectrum)
            better(eval_plan(plan), plan)

    # --- greedy densification ---
    remaining = list(queue)
    if condition == "A":
        # Technical-only: over-provision. Build every remaining candidate as early
        # as possible at max power, ignoring cash (H1: returned plans exhaust K).
        trial = _clone_plan(best_plan)
        trial["power_frac"] = float(powers[-1])
        # Prefer spectrum that maximized q on the empty seed.
        d = 0
        for sid in remaining:
            while d < horizon and trial["builds"][d]:
                d += 1
            if d >= horizon:
                break
            trial["builds"][d] = [sid]
            d += 1
        best_plan, best_res = trial, eval_plan(trial)

    elif condition == "B":
        # Techno-economic only: add a site only when cash improves under q_tilde.
        improved = True
        while remaining and improved:
            improved = False
            local = None
            for sid in remaining:
                for day in range(min(horizon, 6)):  # prefer early builds
                    if best_plan["builds"][day]:
                        continue
                    trial = _clone_plan(best_plan)
                    trial["builds"][day] = [sid]
                    res = eval_plan(trial)
                    if res["cash_fail"]:
                        continue
                    key = (_min_cash(res), -day)
                    if local is None or key > local[0]:
                        local = (key, trial, res, sid)
            if local is not None and (
                best_res["cash_fail"] or local[0][0] > _min_cash(best_res) + 1.0
            ):
                _, best_plan, best_res, sid = local
                remaining.remove(sid)
                improved = True
        if best_res["cash_fail"]:
            best_plan = _empty_plan(horizon, powers[0], splits[0])
            best_res = eval_plan(best_plan)

    else:  # C joint
        # Prefer high power once joint search starts — confirmation twin is harder.
        best_plan["power_frac"] = float(powers[-1])
        best_res = eval_plan(best_plan)
        best_key = (
            int(not best_res["cash_fail"] and not best_res["rate_fail"]),
            _min_cash(best_res),
            _mean_q(best_res),
        )
        improved = True
        while remaining and improved:
            improved = False
            local = None
            for sid in remaining:
                for day in range(horizon):
                    if best_plan["builds"][day]:
                        continue
                    trial = _clone_plan(best_plan)
                    trial["builds"][day] = [sid]
                    trial["power_frac"] = float(powers[-1])
                    res = eval_plan(trial)
                    feas = int(not res["cash_fail"] and not res["rate_fail"])
                    key = (feas, _min_cash(res), _mean_q(res))
                    if local is None or key > local[0]:
                        local = (key, trial, res, sid)
            if local is None:
                break
            key, trial, res, sid = local
            if key > best_key:
                best_key = key
                best_plan, best_res = trial, res
                remaining.remove(sid)
                improved = True
                # Stop densifying once jointly feasible with cash headroom.
                if key[0] == 1 and _mean_q(res) >= q_min + 0.05:
                    break
            else:
                break

        if best_res["cash_fail"] or best_res["rate_fail"]:
            for power in powers:
                for spectrum in splits:
                    plan = _empty_plan(horizon, power, spectrum)
                    res = eval_plan(plan)
                    if not res["cash_fail"] and not res["rate_fail"]:
                        best_plan, best_res = plan, res
                        break
                else:
                    continue
                break

    return {
        "condition": condition,
        "plan": best_plan,
        "search_result": best_res,
        "q_tilde": q_tilde if condition == "B" else None,
    }
