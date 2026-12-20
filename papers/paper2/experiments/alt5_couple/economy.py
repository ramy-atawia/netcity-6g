"""Shared cash / churn map used by both low and high twins."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from .campaign import CampaignWorld, Site


@dataclass
class DayEco:
    cash: float
    subscribers: float
    q: float
    e_j: float
    revenue: float
    opex: float
    capex: float
    salvage: float
    cash_next: float
    subscribers_next: float
    q_sat: float
    degradation: float
    build_affordable: bool
    cash_ok: bool


def rival_q(cfg: dict[str, Any], day: int, horizon: int) -> float:
    start = float(cfg["rival"]["q_riv_start"])
    end = float(cfg["rival"]["q_riv_end"])
    if horizon <= 1:
        return end
    return start + (end - start) * (day / (horizon - 1))


def bytes_per_sub(cfg: dict[str, Any], day: int, horizon: int) -> float:
    start = float(cfg["demand"]["bytes_per_sub_day_start"])
    end = float(cfg["demand"]["bytes_per_sub_day_end"])
    if horizon <= 1:
        return end
    return start + (end - start) * (day / (horizon - 1))


def churn_delta(
    cfg: dict[str, Any],
    q: float,
    q_riv: float,
    q_sat: float,
) -> float:
    """Signed rival churn flow ΔM(q, q_riv, Q)."""
    steep = float(cfg["churn"]["logistic_steepness"])
    scale = float(cfg["churn"]["delta_m_scale"])
    # Quality advantage vs rival, softened by satisfaction stock.
    adv = (q * (0.5 + 0.5 * q_sat) - q_riv)
    logistic = 1.0 / (1.0 + np.exp(-steep * adv))
    # Center at 0.5 so equal quality ≈ zero net rival flow.
    return float(scale * (2.0 * logistic - 1.0))


def step_economy(
    world: CampaignWorld,
    *,
    cash: float,
    subscribers: float,
    q_sat: float,
    degradation: float,
    installed: list[Site],
    built_today: list[Site],
    sold_today: list[Site],
    q: float,
    energy_j_by_site: dict[str, float],
    day: int,
) -> DayEco:
    cfg = world.cfg
    horizon = int(cfg["horizon_days"])
    q_riv = rival_q(cfg, day, horizon)
    rho = float(cfg["prices"]["rho"])
    eta = float(cfg["prices"]["eta_per_j"])
    alpha = float(cfg["prices"]["salvage_alpha"])

    capex = float(sum(s.build_cost for s in built_today))
    salvage = float(alpha * sum(s.build_cost for s in sold_today))
    build_affordable = capex <= cash + 1e-9

    revenue = rho * subscribers * q
    # Site OPEX: fixed rent-like + energy + degradation maintenance.
    opex = 0.0
    e_total = 0.0
    for s in installed:
        e_j = float(energy_j_by_site.get(s.site_id, 0.0))
        e_total += e_j
        maint = 0.05 * s.fixed_opex * degradation
        opex += s.fixed_opex + eta * e_j + maint
    # Shared rent / backhaul proxy proportional to installed count.
    opex += 40.0 * len(installed)

    cash_next = cash + revenue - opex - capex + salvage
    # Churn + exogenous market flows.
    delta_m = churn_delta(cfg, q, q_riv, q_sat)
    new_m = float(cfg["churn"]["new_market_per_day"])
    exit_m = float(cfg["churn"]["exit_per_day"])
    subscribers_next = max(0.0, subscribers + delta_m + new_m - exit_m)

    # Satisfaction spreads toward served quality; degradation grows with energy load.
    q_sat_next = float(np.clip(0.7 * q_sat + 0.3 * q, 0.0, 1.0))
    e_max = float(cfg["caps"]["e_max_j"])
    deg_next = float(np.clip(0.85 * degradation + 0.15 * (e_total / max(e_max, 1.0)), 0.05, 2.0))

    return DayEco(
        cash=cash,
        subscribers=subscribers,
        q=q,
        e_j=e_total,
        revenue=revenue,
        opex=opex,
        capex=capex,
        salvage=salvage,
        cash_next=cash_next,
        subscribers_next=subscribers_next,
        q_sat=q_sat_next,
        degradation=deg_next,
        build_affordable=build_affordable,
        cash_ok=build_affordable and cash_next >= 0.0,
    )
