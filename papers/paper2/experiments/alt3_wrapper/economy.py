"""Techno-economic cash / churn wrapper matching letter equations.

Uses daily q_t and per-site energy from the radio map; does not recompute
channels. Equations: revenue (rho M q), OPEX, CAPEX/salvage, cash update,
and churn ΔM(q, q_riv, Q) with exogenous new-market / exit flows.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from radio_des import Site


@dataclass
class EcoState:
    cash: float
    subscribers: float
    satisfaction: float  # Q_t aggregate in [0, 1]
    wear: dict[str, float] = field(default_factory=dict)  # W_{n,t}


@dataclass
class DayEcoOut:
    revenue: float
    opex: float
    capex: float
    salvage: float
    cash_next: float
    subscribers_next: float
    satisfaction_next: float
    delta_m: float
    cash_ok: bool  # I+ <= K_t and K_{t+1} projected path step >= 0


def rival_q(cfg: dict[str, Any], day: int, horizon: int) -> float:
    r = cfg["rival"]
    a, b = float(r["q_riv_start"]), float(r["q_riv_end"])
    if horizon <= 1:
        return b
    return a + (b - a) * day / (horizon - 1)


def demand_bytes(cfg: dict[str, Any], day: int, horizon: int) -> float:
    d = cfg["demand"]
    a, b = float(d["bytes_per_sub_day_start"]), float(d["bytes_per_sub_day_end"])
    if horizon <= 1:
        return b
    return a + (b - a) * day / (horizon - 1)


def maintenance(wear: float, fixed_opex: float) -> float:
    return 0.15 * fixed_opex * wear


def step_economy(
    cfg: dict[str, Any],
    state: EcoState,
    sites: list[Site],
    installed_before: set[str],
    installed_after: set[str],
    q_t: float,
    energy_j: dict[str, float],
    q_riv: float,
    build_ids: set[str],
    sell_ids: set[str],
) -> DayEcoOut:
    prices = cfg["prices"]
    churn = cfg["churn"]
    rho = float(prices["rho"])
    eta = float(prices["eta_per_j"])
    alpha = float(prices["salvage_alpha"])

    site_by = {s.sid: s for s in sites}
    # CAPEX / salvage from build decision
    capex = 0.0
    for sid in build_ids:
        capex += site_by[sid].build_cost
    salvage = 0.0
    for sid in sell_ids:
        salvage += alpha * site_by[sid].build_cost

    # OPEX on installed_after
    opex = 0.0
    rent = 50.0 * len(installed_after)  # frozen site rent proxy
    bh = 30.0 * len(installed_after)  # backhaul proxy
    for sid in installed_after:
        s = site_by[sid]
        w = state.wear.get(sid, 0.0)
        e = float(energy_j.get(sid, 0.0))
        opex += s.fixed_opex + eta * e + maintenance(w, s.fixed_opex)
    opex += rent + bh

    # Letter eq. (revenue): R_t = rho * M_t * q_t (freeze rho is scenario-scaled).
    # With freeze rho=0.02, daily revenue is small vs site opex; CAPEX dominates
    # cash failures when a condition builds without the I+<=K_t gate.
    revenue = rho * state.subscribers * q_t

    cash_next = state.cash + revenue - opex - capex + salvage
    afford = capex <= state.cash + 1e-9
    cash_ok = afford and cash_next >= -1e-9

    # Churn: logistic on quality gap vs rival, scaled
    # ΔM = scale * (2*sigmoid(steep*(q - q_riv)) - 1) * (0.5 + 0.5*Q)
    steep = float(churn["logistic_steepness"])
    scale = float(churn["delta_m_scale"])
    gap = q_t - q_riv
    sig = 1.0 / (1.0 + np.exp(-steep * gap))
    delta_m = scale * (2.0 * sig - 1.0) * (0.5 + 0.5 * state.satisfaction)
    n_plus = float(churn["new_market_per_day"])
    n_minus = float(churn["exit_per_day"])
    subs_next = max(0.0, state.subscribers + delta_m + n_plus - n_minus)

    # Satisfaction spreads toward daily q
    sat_next = float(np.clip(0.7 * state.satisfaction + 0.3 * q_t, 0.0, 1.0))

    return DayEcoOut(
        revenue=float(revenue),
        opex=float(opex),
        capex=float(capex),
        salvage=float(salvage),
        cash_next=float(cash_next),
        subscribers_next=float(subs_next),
        satisfaction_next=sat_next,
        delta_m=float(delta_m),
        cash_ok=bool(cash_ok),
    )


def update_wear(state: EcoState, energy_j: dict[str, float], installed: set[str]) -> dict[str, float]:
    wear = dict(state.wear)
    for sid in installed:
        e = float(energy_j.get(sid, 0.0))
        # normalize vs ~1e8 J/day soft reference
        load = min(e / 1.0e8, 2.0)
        wear[sid] = float(np.clip(0.9 * wear.get(sid, 0.0) + 0.05 * load, 0.0, 1.0))
    for sid in list(wear.keys()):
        if sid not in installed:
            wear[sid] = float(0.95 * wear[sid])
    return wear


def horizon_cash_feasible(cash_path: list[float], build_afford_flags: list[bool]) -> bool:
    if not all(build_afford_flags):
        return False
    return all(k >= -1e-9 for k in cash_path)
