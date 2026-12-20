"""Conditions A / B / C on the fixed candidate grid (no LLM)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from .biz import BizHorizonResult, earth_energy_proxy, eval_biz_horizon, fixed_q_tilde_path
from .candidates import Candidate, build_candidate_grid
from .config import Q_TILDE
from .geometry import Geometry, build_geometry
from .tech import TechDayResult, eval_tech_day


@dataclass
class PlanScore:
    candidate: Candidate
    tech_ok: bool
    cash_ok: bool
    joint_ok: bool
    q_path: list[float]
    e_path: list[dict[str, float]]
    tech_days: list[TechDayResult]
    biz: BizHorizonResult
    # Proxy scores used under B search (fixed q̃)
    used_q_tilde: bool = False


@dataclass
class ConditionResult:
    condition: str
    chosen: PlanScore | None
    n_candidates: int
    n_accepted: int
    accepted_share: float
    cash_fail: bool  # chosen plan violates cash after true scoring
    rate_fail: bool  # chosen plan violates tech after true scoring
    # For empty accepted set: no plan returned
    no_plan: bool


def _score_true(
    geom: Geometry,
    cand: Candidate,
    cfg: dict[str, Any],
    rng: np.random.Generator,
) -> PlanScore:
    """Full F_tech + cash path for one candidate over the horizon."""
    h = int(cfg["horizon_days"])
    installed = cand.installed_set(geom)
    schedule = cand.build_schedule(h)
    q_path: list[float] = []
    e_path: list[dict[str, float]] = []
    tech_days: list[TechDayResult] = []
    # Installed set is constant after day-0 build in this stand-in.
    for day in range(h):
        tr = eval_tech_day(
            geom,
            installed,
            cand.power_frac,
            cand.spectrum,
            cfg,
            day,
            rng,
            use_interference=True,
        )
        tech_days.append(tr)
        q_path.append(tr.q_t)
        e_path.append(tr.e_n)

    biz = eval_biz_horizon(geom, schedule, q_path, e_path, cfg)
    tech_ok = all(td.tech_ok for td in tech_days)
    return PlanScore(
        candidate=cand,
        tech_ok=tech_ok,
        cash_ok=biz.cash_ok,
        joint_ok=tech_ok and biz.cash_ok,
        q_path=q_path,
        e_path=e_path,
        tech_days=tech_days,
        biz=biz,
        used_q_tilde=False,
    )


def _score_b_proxy(
    geom: Geometry,
    cand: Candidate,
    cfg: dict[str, Any],
) -> tuple[bool, list[float], list[dict[str, float]], BizHorizonResult]:
    """Cash search under fixed q̃_t (no interference / no TR path loss)."""
    h = int(cfg["horizon_days"])
    installed = cand.installed_set(geom)
    schedule = cand.build_schedule(h)
    q_path = fixed_q_tilde_path(cfg, Q_TILDE)
    e_one = earth_energy_proxy(geom, installed, cand.power_frac, cfg)
    e_path = [dict(e_one) for _ in range(h)]
    biz = eval_biz_horizon(geom, schedule, q_path, e_path, cfg)
    return biz.cash_ok, q_path, e_path, biz


def _pick_best(accepted: list[PlanScore], prefer: str) -> PlanScore | None:
    """Deterministic pick among accepted: tech→max q; cash→terminal K; joint→both."""
    if not accepted:
        return None

    def key(ps: PlanScore) -> tuple:
        mean_q = float(np.mean(ps.q_path)) if ps.q_path else 0.0
        n_sites = len(ps.candidate.build_ids)
        terminal = ps.biz.days[-1].k_next if ps.biz.days else 0.0
        if prefer == "tech":
            # Greedy densification: higher q, then more sites (stresses CAPEX).
            return (mean_q, n_sites, ps.candidate.power_frac, -ps.candidate.cid)
        if prefer == "cash":
            return (terminal, -n_sites, -ps.candidate.cid)
        return (mean_q, terminal, -n_sites, -ps.candidate.cid)

    return max(accepted, key=key)


def run_condition(
    condition: str,
    cfg: dict[str, Any],
    seed: int,
) -> ConditionResult:
    """Search under A/B/C constraints; score failures with the true twin."""
    rng = np.random.default_rng(seed)
    geom = build_geometry(cfg)
    grid = build_candidate_grid(geom, cfg)
    n = len(grid)

    if condition == "A":
        # Search under tech only; score cash after choose.
        accepted_true: list[PlanScore] = []
        for cand in grid:
            # Independent RNG stream per candidate for fair comparison within seed.
            crng = np.random.default_rng(seed + 10007 * (cand.cid + 1))
            ps = _score_true(geom, cand, cfg, crng)
            if ps.tech_ok:
                accepted_true.append(ps)
        chosen = _pick_best(accepted_true, prefer="tech")
        n_acc = len(accepted_true)
        cash_fail = bool(chosen is not None and not chosen.cash_ok)
        rate_fail = bool(chosen is not None and not chosen.tech_ok)
        return ConditionResult(
            condition="A",
            chosen=chosen,
            n_candidates=n,
            n_accepted=n_acc,
            accepted_share=n_acc / max(n, 1),
            cash_fail=cash_fail,
            rate_fail=rate_fail,
            no_plan=chosen is None,
        )

    if condition == "B":
        # Search under cash with fixed q̃; after choose, run true tech.
        proxy_ok: list[Candidate] = []
        proxy_biz: dict[int, BizHorizonResult] = {}
        for cand in grid:
            ok, _, _, biz = _score_b_proxy(geom, cand, cfg)
            if ok:
                proxy_ok.append(cand)
                proxy_biz[cand.cid] = biz
        # Pick among proxy-feasible by terminal cash (using q̃ path).
        if proxy_ok:
            def bkey(c: Candidate) -> tuple:
                b = proxy_biz[c.cid]
                terminal = b.days[-1].k_next if b.days else 0.0
                return (terminal, -len(c.build_ids), -c.cid)

            pick = max(proxy_ok, key=bkey)
            crng = np.random.default_rng(seed + 10007 * (pick.cid + 1))
            chosen = _score_true(geom, pick, cfg, crng)
        else:
            chosen = None
        n_acc = len(proxy_ok)
        cash_fail = bool(chosen is not None and not chosen.cash_ok)
        rate_fail = bool(chosen is not None and not chosen.tech_ok)
        return ConditionResult(
            condition="B",
            chosen=chosen,
            n_candidates=n,
            n_accepted=n_acc,
            accepted_share=n_acc / max(n, 1),
            cash_fail=cash_fail,
            rate_fail=rate_fail,
            no_plan=chosen is None,
        )

    if condition == "C":
        accepted_j: list[PlanScore] = []
        for cand in grid:
            crng = np.random.default_rng(seed + 10007 * (cand.cid + 1))
            ps = _score_true(geom, cand, cfg, crng)
            if ps.joint_ok:
                accepted_j.append(ps)
        chosen = _pick_best(accepted_j, prefer="joint")
        n_acc = len(accepted_j)
        cash_fail = bool(chosen is not None and not chosen.cash_ok)
        rate_fail = bool(chosen is not None and not chosen.tech_ok)
        return ConditionResult(
            condition="C",
            chosen=chosen,
            n_candidates=n,
            n_accepted=n_acc,
            accepted_share=n_acc / max(n, 1),
            cash_fail=cash_fail,
            rate_fail=rate_fail,
            no_plan=chosen is None,
        )

    raise ValueError(f"unknown condition {condition}")
