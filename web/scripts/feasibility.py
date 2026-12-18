#!/usr/bin/env python3
"""
Mathematical feasibility checks for NetCity (see docs/feasibility.md).

  A) Fleet LP  — exists a static site mix that is cash-nonnegative at a target pop
  B) Horizon MIP — exists a daily build/service plan with cash, pop ≥ floors

Uses PuLP with HiGHS (preferred) or CBC. Exit 0 if required checks pass.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass

import pulp

# --- Params mirrored from web/src/game/params.ts + engine.ts site specs ------

PARAMS = {
    "startCash": 160_000,
    "overheadPerDay": 5_000,
    "energyFactor": 0.45,
    "maintenanceFactor": 2.0,
    "taxScale": 0.75,
    "wearDaysIdle": 22,
    "wearLoadFactor": 2,
    "serviceCostFraction": 0.25,
    "rivalStart": 0.58,
    "rivalMax": 0.93,
    "rivalTauDays": 12,
    "demandGrowthPerDay": 0.045,
    "joinRatePerDay": 0.3,
    "leaveRatePerDay": 0.5,
}

SITES = {
    "macro": {"cost": 60_000, "upkeep": 2_800, "capacity": 1_400},
    "small": {"cost": 15_000, "upkeep": 800, "capacity": 450},
    "subthz": {"cost": 35_000, "upkeep": 550, "capacity": 1_000},
}

# Exact aggregates from `npm run feasibility` (engine newGame).
MARKET = 51_660
START_POP = 890
START_SITES = {"macro": 1, "small": 1, "subthz": 0}
# Mean tax $/person/day across zones (home 6, shops 13, industry 8) ≈ 8
TAX_PER_PERSON_DAY = 8.0
# Mean demand units per person at activity=1
DEMAND_PER_PERSON = 1.15
# Cap on total daily upkeep for McCormick linearization of upkeep×wear
UPKEEP_MAX = 30 * SITES["macro"]["upkeep"]


def solver():
    if "HiGHS" in pulp.listSolvers(onlyAvailable=True):
        return pulp.HiGHS(msg=False)
    return pulp.PULP_CBC_CMD(msg=False)


@dataclass
class CheckResult:
    name: str
    required: bool
    ok: bool
    detail: str


def fleet_lp(target_share: float = 0.18) -> CheckResult:
    """Static fleet: min upkeep s.t. capacity & daily net ≥ 0 at target pop."""
    P_star = target_share * MARKET
    D_star = P_star * DEMAND_PER_PERSON
    income = PARAMS["taxScale"] * TAX_PER_PERSON_DAY * P_star

    prob = pulp.LpProblem("fleet_lp", pulp.LpMinimize)
    n = {k: pulp.LpVariable(f"n_{k}", lowBound=0, cat="Integer") for k in SITES}
    prob += pulp.lpSum(n[k] * SITES[k]["upkeep"] for k in SITES)

    cap = pulp.lpSum(n[k] * SITES[k]["capacity"] for k in SITES)
    prob += cap >= D_star, "capacity_covers_demand"

    upkeep = pulp.lpSum(n[k] * SITES[k]["upkeep"] for k in SITES)
    # Energy at full assigned load ≈ energyFactor * upkeep; wear≈0 in steady serviced fleet
    energy = PARAMS["energyFactor"] * upkeep
    opex = PARAMS["overheadPerDay"] + upkeep + energy
    prob += income >= opex, "daily_net_nonneg"
    prob += pulp.lpSum(n[k] for k in SITES) >= 1, "at_least_one_site"

    status = prob.solve(solver())
    if pulp.LpStatus[status] != "Optimal":
        return CheckResult(
            "fleet_lp",
            True,
            False,
            f"INFEASIBLE at share={target_share:.0%} (P*={P_star:.0f}, income/day={income:.0f})",
        )
    counts = {k: int(pulp.value(n[k]) or 0) for k in SITES}
    up = sum(counts[k] * SITES[k]["upkeep"] for k in SITES)
    opex_v = PARAMS["overheadPerDay"] + up + PARAMS["energyFactor"] * up
    return CheckResult(
        "fleet_lp",
        True,
        True,
        f"FEASIBLE share={target_share:.0%} fleet={counts} "
        f"income/day={income:.0f} opex/day={opex_v:.0f} net/day={income - opex_v:.0f}",
    )


def horizon_mip(horizon_days: int = 40, min_pop: float = 200) -> CheckResult:
    """
    Daily MILP surrogate: find build/service schedule with C_t ≥ 0, P_t ≥ min_pop.
    Income uses served people U ≤ P and U ≤ Cap/d̄ (linear). Conservative opex
    includes energy at load and maintenance at wear.
    """
    H = horizon_days
    kinds = list(SITES.keys())
    prob = pulp.LpProblem("horizon_mip", pulp.LpMinimize)

    cash = [pulp.LpVariable(f"C_{t}", lowBound=0) for t in range(H + 1)]
    pop = [pulp.LpVariable(f"P_{t}", lowBound=min_pop, upBound=MARKET) for t in range(H + 1)]
    wear = [pulp.LpVariable(f"W_{t}", lowBound=0, upBound=1) for t in range(H + 1)]
    n = {k: [pulp.LpVariable(f"n_{k}_{t}", lowBound=0, cat="Integer") for t in range(H + 1)] for k in kinds}
    build = {k: [pulp.LpVariable(f"b_{k}_{t}", cat="Binary") for t in range(H)] for k in kinds}
    service = [pulp.LpVariable(f"v_{t}", cat="Binary") for t in range(H)]
    served = [pulp.LpVariable(f"U_{t}", lowBound=0) for t in range(H)]
    # McCormick aux for upkeep_t * wear_t
    uw = [pulp.LpVariable(f"uw_{t}", lowBound=0) for t in range(H)]

    # Dummy objective: survive (feasibility); nudge toward more people served
    prob += -pulp.lpSum(served)

    # Initial state (starting fleet)
    prob += cash[0] == PARAMS["startCash"]
    prob += pop[0] == START_POP
    prob += wear[0] == 0
    for k in kinds:
        prob += n[k][0] == START_SITES[k]

    avg_service_cost = sum(SITES[k]["cost"] * START_SITES[k] for k in kinds) / max(
        1, sum(START_SITES.values())
    )
    service_pay = PARAMS["serviceCostFraction"] * avg_service_cost
    wear_step = (1 + PARAMS["wearLoadFactor"] * 0.7) / PARAMS["wearDaysIdle"]

    for t in range(H):
        # At most one build per day
        prob += pulp.lpSum(build[k][t] for k in kinds) <= 1

        for k in kinds:
            prob += n[k][t + 1] == n[k][t] + build[k][t]

        cap = pulp.lpSum(n[k][t] * SITES[k]["capacity"] for k in kinds)
        # Served people limited by pop and capacity
        prob += served[t] <= pop[t]
        prob += served[t] <= cap / DEMAND_PER_PERSON

        income = PARAMS["taxScale"] * TAX_PER_PERSON_DAY * served[t]
        upkeep = pulp.lpSum(n[k][t] * SITES[k]["upkeep"] for k in kinds)
        energy = PARAMS["energyFactor"] * upkeep
        # McCormick envelope for z = upkeep * wear (upkeep∈[0,UPKEEP_MAX], wear∈[0,1])
        prob += uw[t] <= upkeep
        prob += uw[t] <= UPKEEP_MAX * wear[t]
        prob += uw[t] >= upkeep + UPKEEP_MAX * wear[t] - UPKEEP_MAX
        maint = PARAMS["maintenanceFactor"] * uw[t]
        opex = PARAMS["overheadPerDay"] + upkeep + energy + maint
        build_cost = pulp.lpSum(build[k][t] * SITES[k]["cost"] for k in kinds)
        svc = service[t] * service_pay

        prob += cash[t + 1] == cash[t] + income - opex - build_cost - svc
        # Must afford builds/service from current cash (prevents borrowing)
        prob += build_cost + svc <= cash[t]

        # Wear: grows unless serviced; service clears wear
        prob += wear[t + 1] >= wear[t] + wear_step - service[t]
        prob += wear[t + 1] <= wear[t] + wear_step
        prob += wear[t + 1] <= 1 - service[t]

        # Population: pull toward choice-target; under-cover shrinks target
        # Rival quality rises; target share ≈ 1/(1+exp(-(0.7 - Qr)/0.11)) rough
        rival = PARAMS["rivalStart"] + (PARAMS["rivalMax"] - PARAMS["rivalStart"]) * (
            1 - __import__("math").exp(-(t + 1) / PARAMS["rivalTauDays"])
        )
        # Assume sat≈0.65 if well served else lower — use served/pop as sat proxy in linear form:
        # target = MARKET * logistic; approximate with affine of rival only + bonus for serve ratio
        # P_{t+1} <= P_t + join*(MARKET*0.25 - P) ; P_{t+1} >= P_t - leave*(P)
        # Soft: encourage growth when served high via bounds
        join = PARAMS["joinRatePerDay"] * 0.4
        leave = PARAMS["leaveRatePerDay"] * 0.3
        # target_pop rough: MARKET * (0.55 - 0.35*rival) clipped
        target = max(min_pop, MARKET * max(0.05, 0.5 - 0.35 * rival))
        # P_{t+1} - P_t <= join * (target - P_t)^+  ≈ join*(target) as loose upper
        # Use: P_{t+1} <= P_t + join * target  and  P_{t+1} >= P_t - leave * P_t
        # Also P cannot grow without capacity: P_{t+1} <= Cap/d̄ * 1.2 + START_POP*0.5
        prob += pop[t + 1] <= pop[t] + join * target
        prob += pop[t + 1] >= pop[t] * (1 - leave)
        prob += pop[t + 1] <= (cap / DEMAND_PER_PERSON) * 1.25 + 100

    status = prob.solve(solver())
    st = pulp.LpStatus[status]
    if st != "Optimal":
        return CheckResult(
            "horizon_mip",
            True,
            False,
            f"INFEASIBLE over {H} days (status={st})",
        )

    builds = []
    for t in range(H):
        for k in kinds:
            if (pulp.value(build[k][t]) or 0) > 0.5:
                builds.append(f"d{t+1}:{k}")
    services = sum(1 for t in range(H) if (pulp.value(service[t]) or 0) > 0.5)
    final_n = {k: int(pulp.value(n[k][H]) or 0) for k in kinds}
    return CheckResult(
        "horizon_mip",
        True,
        True,
        f"FEASIBLE H={H}d final_cash={pulp.value(cash[H]):.0f} "
        f"final_pop={pulp.value(pop[H]):.0f} fleet={final_n} "
        f"builds={len(builds)} services={services} plan={builds[:12]}{'…' if len(builds)>12 else ''}",
    )


def idle_cash_flow_bound(days: int = 35) -> CheckResult:
    """
    Analytic bound: fixed starting fleet, no builds.
    Upper-bound income (full serve of START_POP) minus lower-bound cost
    (overhead + upkeep only). If cash still hits zero by `days`, idle must fail.
    Engine certificate remains authoritative when this bound is weak.
    """
    upkeep = sum(START_SITES[k] * SITES[k]["upkeep"] for k in SITES)
    income_hi = PARAMS["taxScale"] * TAX_PER_PERSON_DAY * START_POP
    cost_lo = PARAMS["overheadPerDay"] + upkeep
    net_hi = income_hi - cost_lo
    # Also a tighter "typical" net including energy at moderate load (not a proof).
    net_typ = income_hi - (cost_lo + PARAMS["energyFactor"] * upkeep * 0.5)
    cash_opt = PARAMS["startCash"] + net_hi * days
    cash_typ = PARAMS["startCash"] + net_typ * days
    if cash_opt < 0:
        return CheckResult(
            "idle_bound",
            False,
            True,
            f"PRESSURE_PROOF: even optimistic idle net/day={net_hi:.0f} → cash@{days}d={cash_opt:.0f}",
        )
    return CheckResult(
        "idle_bound",
        False,
        True,
        f"info: optimistic net/day={net_hi:.0f} cash_opt@{days}d={cash_opt:.0f}; "
        f"typical net/day={net_typ:.0f} cash_typ@{days}d={cash_typ:.0f} (engine cert proves fail@~18d)",
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--horizon", type=int, default=40)
    ap.add_argument("--share", type=float, default=0.18)
    args = ap.parse_args()

    results = [
        fleet_lp(args.share),
        fleet_lp(0.12),
        horizon_mip(args.horizon),
        idle_cash_flow_bound(35),
    ]

    print("NetCity feasibility solver")
    print("=" * 60)
    failed_required = False
    for r in results:
        flag = "OK " if r.ok else "FAIL"
        req = "required" if r.required else "info"
        print(f"[{flag}] ({req}) {r.name}: {r.detail}")
        if r.required and not r.ok:
            failed_required = True

    print("=" * 60)
    if failed_required:
        print("RESULT: INFEASIBLE — required solver check failed")
        return 1
    print("RESULT: FEASIBLE — required LP/MIP checks passed")
    print("Run `npm run feasibility` for exact engine certificates.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
