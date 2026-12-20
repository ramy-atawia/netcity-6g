"""Techno-economic stock-and-flow: cash K, subscribers M, churn, OPEX/CAPEX."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

import numpy as np

from .geometry import Geometry, site_by_id


def logistic(x: float, steep: float) -> float:
    return 1.0 / (1.0 + np.exp(-steep * x))


def delta_m(q_t: float, q_riv: float, q_sat: float, cfg: dict[str, Any]) -> float:
    """Net rival churn J+ - J- via logistic of quality gap (letter eq. churn)."""
    ch = cfg["churn"]
    gap = q_t - q_riv
    # Blend with block satisfaction so local failures damp gains.
    score = 0.7 * gap + 0.3 * (q_sat - q_riv)
    signed = 2.0 * logistic(score, float(ch["logistic_steepness"])) - 1.0
    return float(ch["delta_m_scale"]) * signed


@dataclass
class BizDayResult:
    k_t: float
    k_next: float
    m_t: float
    m_next: float
    r_t: float
    o_t: float
    i_plus: float
    i_minus: float
    q_sat: float
    cash_ok_day: bool  # I+ <= K_t


@dataclass
class BizHorizonResult:
    days: list[BizDayResult]
    cash_ok: bool  # I+_t <= K_t every day and K_{t+τ} >= 0 over horizon
    min_cash: float


def rival_q(day: int, cfg: dict[str, Any]) -> float:
    riv = cfg["rival"]
    h = max(int(cfg["horizon_days"]) - 1, 1)
    return float(riv["q_riv_start"]) + (day / h) * (
        float(riv["q_riv_end"]) - float(riv["q_riv_start"])
    )


def opex_day(
    installed: Iterable[str],
    e_n: dict[str, float],
    geom: Geometry,
    cfg: dict[str, Any],
    degradation: dict[str, float],
) -> float:
    prices = cfg["prices"]
    by_id = site_by_id(geom)
    total = 0.0
    for sid in installed:
        s = by_id[sid]
        maint = 0.05 * s.fixed_opex * degradation.get(sid, 0.0)
        total += s.fixed_opex + float(prices["eta_per_j"]) * e_n.get(sid, 0.0) + maint
    # Frozen rent / backhaul surcharge proportional to site count (scenario param).
    n = max(len(list(installed)), 1)
    total += 50.0 * n  # O_rent + O_bh stand-in
    return total


def eval_biz_horizon(
    geom: Geometry,
    build_schedule: list[dict[str, int]],
    q_path: list[float],
    e_path: list[dict[str, float]],
    cfg: dict[str, Any],
) -> BizHorizonResult:
    """Advance K, M over H days. build_schedule[t] maps sid -> {+1 build, -1 sell, 0 keep}.

    Enforces letter constraints in the returned flag: I+_t <= K_t and K>=0.
    """
    by_id = site_by_id(geom)
    prices = cfg["prices"]
    ch = cfg["churn"]
    h = int(cfg["horizon_days"])

    installed = {s.sid for s in geom.sites if s.initially_installed}
    k = float(cfg["initial"]["cash"])
    m = float(cfg["initial"]["subscribers"])
    q_sat = float(q_path[0]) if q_path else 0.5
    degradation = {s.sid: 0.0 for s in geom.sites}

    days: list[BizDayResult] = []
    cash_ok = True
    min_cash = k

    for t in range(h):
        actions = build_schedule[t] if t < len(build_schedule) else {}
        i_plus = 0.0
        i_minus = 0.0
        for sid, act in actions.items():
            if act == 1 and sid not in installed:
                i_plus += by_id[sid].build_cost
            elif act == -1 and sid in installed:
                i_minus += float(prices["salvage_alpha"]) * by_id[sid].build_cost

        day_ok = i_plus <= k + 1e-9
        if not day_ok:
            cash_ok = False

        # Apply builds only up to cash (physical install still attempted for scoring).
        # Letter: infeasible if I+ > K; we still record the attempted path.
        for sid, act in actions.items():
            if act == 1 and sid not in installed:
                installed.add(sid)
            elif act == -1 and sid in installed:
                installed.discard(sid)

        q_t = float(q_path[t]) if t < len(q_path) else float(q_path[-1])
        e_n = e_path[t] if t < len(e_path) else e_path[-1]
        # Only count energy for currently installed sites.
        e_n_use = {sid: e_n.get(sid, 0.0) for sid in installed}

        # Letter eq. revenue: R_t = ρ M_t q_t (freeze ρ used as-is).
        r_t = float(prices["rho"]) * m * q_t
        o_t = opex_day(installed, e_n_use, geom, cfg, degradation)
        k_next = k + r_t - o_t - i_plus + i_minus

        q_riv = rival_q(t, cfg)
        dm = delta_m(q_t, q_riv, q_sat, cfg)
        n_plus = float(ch["new_market_per_day"])
        n_minus = float(ch["exit_per_day"])
        m_next = max(0.0, m + dm + n_plus - n_minus)

        q_sat = 0.7 * q_sat + 0.3 * q_t
        for sid in installed:
            degradation[sid] = min(1.0, degradation.get(sid, 0.0) + 1e-3 * e_n_use.get(sid, 0.0) / 1e9)

        days.append(
            BizDayResult(
                k_t=k,
                k_next=k_next,
                m_t=m,
                m_next=m_next,
                r_t=r_t,
                o_t=o_t,
                i_plus=i_plus,
                i_minus=i_minus,
                q_sat=q_sat,
                cash_ok_day=day_ok,
            )
        )
        k, m = k_next, m_next
        min_cash = min(min_cash, k)
        if k < -1e-9:
            cash_ok = False

    return BizHorizonResult(days=days, cash_ok=cash_ok, min_cash=min_cash)


def fixed_q_tilde_path(cfg: dict[str, Any], q_tilde: float) -> list[float]:
    return [float(q_tilde)] * int(cfg["horizon_days"])


def earth_energy_proxy(
    geom: Geometry,
    installed: list[str],
    power_frac: float,
    cfg: dict[str, Any],
) -> dict[str, float]:
    """Energy without interference: EARTH at chosen power, load=0.5."""
    from .tech import earth_pin_w

    by_id = site_by_id(geom)
    out = {}
    for sid in installed:
        s = by_id[sid]
        pin = earth_pin_w(s, power_frac * s.p_max_w, load=0.5)
        out[sid] = pin * 86400.0
    return out
