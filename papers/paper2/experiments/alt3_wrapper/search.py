"""A / B / C candidate-pool search for Alternative 3.

Shared finite candidate space from the freeze (build subsets × power ×
spectrum). Sticky open-loop plans: builds applied on the first day they are
affordable under the condition's rules (A ignores affordability), controls held
for the horizon.

Metrics (per seed, then averaged):
  accepted_share   = |{plans condition accepts}| / |candidates|
  cash_fail_share  = |{accepted plans with real cash failure}| / |candidates|
  rate_fail_share  = |{accepted plans with real rate failure}| / |candidates|
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np

from economy import (
    EcoState,
    demand_bytes,
    rival_q,
    step_economy,
    update_wear,
)
from radio_des import RadioDES, Site, tech_feasible, tilde_energy, tilde_q

Condition = Literal["A", "B", "C"]


@dataclass
class Plan:
    builds: frozenset[str]
    power_frac: float
    spectrum: tuple[float, float]


@dataclass
class PlanEval:
    tech_ok: bool
    cash_ok_real: bool
    cash_ok_tilde: bool
    mean_q: float
    final_cash: float


@dataclass
class RunResult:
    condition: str
    accepted_share: float
    cash_fail_share: float
    rate_fail_share: float
    n_candidates: int
    n_accepted: int


def day_rng(seed: int, day: int) -> np.random.Generator:
    return np.random.default_rng(seed * 1009 + day * 17)


def _remaining(sites: list[Site], installed0: set[str]) -> list[str]:
    return [s.sid for s in sites if s.sid not in installed0]


def candidate_space(cfg: dict[str, Any], sites: list[Site], installed0: set[str]) -> list[Plan]:
    """Freeze short list: empty / singles / pairs / triples / all-remaining.

    Larger build sets are required so some tech-feasible densification plans
    violate I+ <= K_t (H1), while empty/singleton plans can miss q_min (H2).
    """
    rem = _remaining(sites, installed0)
    build_sets: list[frozenset[str]] = [frozenset()]
    for sid in rem:
        build_sets.append(frozenset([sid]))
    for i, a in enumerate(rem):
        for b in rem[i + 1 :]:
            build_sets.append(frozenset([a, b]))
    for i, a in enumerate(rem):
        for j, b in enumerate(rem[i + 1 :], start=i + 1):
            for c in rem[j + 1 :]:
                build_sets.append(frozenset([a, b, c]))
    if len(rem) >= 4:
        build_sets.append(frozenset(rem))
    # de-dup while preserving order
    seen: set[frozenset[str]] = set()
    uniq: list[frozenset[str]] = []
    for b in build_sets:
        if b not in seen:
            seen.add(b)
            uniq.append(b)
    powers = [float(p) for p in cfg["power_levels"]]
    splits = [tuple(float(x) for x in s) for s in cfg["spectrum_splits"]]
    out: list[Plan] = []
    for builds in uniq:
        for p in powers:
            for sp in splits:
                out.append(Plan(builds=builds, power_frac=p, spectrum=sp))
    return out


def _simulate_horizon(
    radio: RadioDES,
    cfg: dict[str, Any],
    sites: list[Site],
    installed0: set[str],
    plan: Plan,
    seed: int,
    *,
    use_real_radio: bool,
    radio_cache: dict | None = None,
) -> tuple[bool, bool, EcoState, list[float]]:
    """Returns (tech_ok, cash_ok, final_state, q_path).

    Builds in the sticky plan are applied on day 0. cash_ok requires
    I+_0 <= K_0 and K_t >= 0 for all days (letter biz constraints).
    """
    state = EcoState(
        cash=float(cfg["initial"]["cash"]),
        subscribers=float(cfg["initial"]["subscribers"]),
        satisfaction=0.8,
        wear={},
    )
    installed = set(installed0)
    horizon = int(cfg["horizon_days"])
    tech_ok = True
    cash_path: list[float] = []
    q_path: list[float] = []
    afford0 = True

    for t in range(horizon):
        builds = set(plan.builds) if t == 0 else set()
        builds = {b for b in builds if b not in installed}
        installed_after = installed | builds
        q_riv = rival_q(cfg, t, horizon)
        bps = demand_bytes(cfg, t, horizon)

        if use_real_radio:
            # Cache ignores subscriber drift (second-order); key on deployment + controls.
            key = (
                frozenset(installed_after),
                plan.power_frac,
                plan.spectrum,
                t,
                seed,
                round(bps, 3),
                int(state.subscribers),
            )
            out = None
            if radio_cache is not None and key in radio_cache:
                out = radio_cache[key]
            else:
                out = radio.simulate_day(
                    installed_after,
                    plan.power_frac,
                    plan.spectrum,
                    bps,
                    state.subscribers,
                    day_rng(seed, t),
                    blockage=True,
                )
                if radio_cache is not None:
                    radio_cache[key] = out
            q_t, energy = out.q_t, out.energy_j
            if not tech_feasible(out, cfg):
                tech_ok = False
        else:
            q_t = tilde_q(installed_after, sites)
            energy = tilde_energy(installed_after, sites, plan.power_frac)

        eco = step_economy(
            cfg, state, sites, installed, installed_after, q_t, energy, q_riv, builds, set()
        )
        if t == 0 and eco.capex > state.cash + 1e-9:
            afford0 = False
        cash_path.append(eco.cash_next)
        q_path.append(q_t)
        state = EcoState(
            cash=eco.cash_next,
            subscribers=eco.subscribers_next,
            satisfaction=eco.satisfaction_next,
            wear=update_wear(state, energy, installed_after),
        )
        installed = installed_after

    cash_ok = afford0 and all(k >= -1e-9 for k in cash_path)
    return tech_ok, cash_ok, state, q_path


def evaluate_plan(
    radio: RadioDES,
    cfg: dict[str, Any],
    sites: list[Site],
    installed0: set[str],
    plan: Plan,
    seed: int,
    radio_cache: dict | None = None,
) -> PlanEval:
    tech_ok, cash_real, final, q_path = _simulate_horizon(
        radio,
        cfg,
        sites,
        installed0,
        plan,
        seed,
        use_real_radio=True,
        radio_cache=radio_cache,
    )
    _, cash_tilde, _, _ = _simulate_horizon(
        radio, cfg, sites, installed0, plan, seed, use_real_radio=False
    )
    return PlanEval(
        tech_ok=tech_ok,
        cash_ok_real=cash_real,
        cash_ok_tilde=cash_tilde,
        mean_q=float(np.mean(q_path) if q_path else 0.0),
        final_cash=float(final.cash),
    )


def run_condition(
    condition: Condition,
    radio: RadioDES,
    cfg: dict[str, Any],
    sites: list[Site],
    installed0: set[str],
    seed: int,
    plans: list[Plan] | None = None,
    evals: list[PlanEval] | None = None,
) -> RunResult:
    plans = plans or candidate_space(cfg, sites, installed0)
    if evals is None:
        evals = [evaluate_plan(radio, cfg, sites, installed0, p, seed) for p in plans]
    n = len(plans)
    accepted = []
    cash_fail = []
    rate_fail = []
    for ev in evals:
        if condition == "A":
            acc = bool(ev.tech_ok)
            cfail = bool(acc and not ev.cash_ok_real)
            rfail = False
        elif condition == "B":
            acc = bool(ev.cash_ok_tilde)
            cfail = bool(acc and not ev.cash_ok_real)
            rfail = bool(acc and not ev.tech_ok)
        else:
            acc = bool(ev.tech_ok and ev.cash_ok_real)
            cfail = False
            rfail = False
        accepted.append(acc)
        cash_fail.append(cfail)
        rate_fail.append(rfail)

    return RunResult(
        condition=condition,
        accepted_share=float(sum(accepted) / max(n, 1)),
        cash_fail_share=float(sum(cash_fail) / max(n, 1)),
        rate_fail_share=float(sum(rate_fail) / max(n, 1)),
        n_candidates=n,
        n_accepted=int(sum(accepted)),
    )


def run_all_conditions(
    radio: RadioDES,
    cfg: dict[str, Any],
    sites: list[Site],
    installed0: set[str],
    seed: int,
) -> dict[str, RunResult]:
    plans = candidate_space(cfg, sites, installed0)
    cache: dict = {}
    evals = [evaluate_plan(radio, cfg, sites, installed0, p, seed, cache) for p in plans]
    return {c: run_condition(c, radio, cfg, sites, installed0, seed, plans, evals) for c in ("A", "B", "C")}
