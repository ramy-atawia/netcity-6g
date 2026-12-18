"""A SimCity-style budget: cash, income from served districts, and upkeep per site.

Each district pays tax in proportion to how well its people are served, so a covered district pays and a
starved one does not. Every site costs a flat upkeep per day. One operating day lasts ECON_DAY_S simulated
seconds, so returns arrive within a session. All figures are game assumptions.
"""

from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .engine import Twin

ECON_DAY_S = 180.0
START_CASH = 220_000
SMALL_START_CASH = 150_000
CITY_INCOME_DAY = 150_000      # what the whole city would pay per day if every district were fully served
SERVED_EXPONENT = 3.0          # poor service is punished harder than a small shortfall
UPKEEP_DAY = {"macro": 2_800, "small": 800, "subthz": 550}
SLEEP_UPKEEP_FACTOR = 0.45
BUILD_TIME_S = {"macro": 40.0, "small": 20.0, "subthz": 12.0}
SELL_REFUND = 0.5
SMALL_BASE, GROWTH_CAP, GROWTH_FLOOR = 0.35, 2.0, 0.15
GROW_PER_DAY = 0.30            # best case: a fully served city gains this much per day
SHRINK_PER_DAY = 0.20          # worst case: a neglected city loses this much per day
GROW_ABOVE = 0.55              # average service needed before people move in
HISTORY_EVERY_S = 6.0


def start_growth(small: bool) -> float:
    return SMALL_BASE if small else 1.0


def update_growth(tw: "Twin") -> None:
    zones = tw.insights.zone_kpis
    if not zones:
        return
    weights = [max(z["demandMbps"], 1.0) for z in zones]
    total_w = sum(weights)
    served = sum(min(1.0, z["satisfaction"]) * w for z, w in zip(zones, weights)) / total_w
    if served >= GROW_ABOVE:
        rate = GROW_PER_DAY * (served - GROW_ABOVE) / (1 - GROW_ABOVE)
    else:
        rate = -SHRINK_PER_DAY * (GROW_ABOVE - served) / GROW_ABOVE
    tw.growth = min(GROWTH_CAP, max(GROWTH_FLOOR, tw.growth + rate / ECON_DAY_S))
    tw.growth_rate = rate


class Economy:
    def __init__(self, tw: "Twin") -> None:
        self.tw = tw
        self.cash = float(SMALL_START_CASH if tw.small_start else START_CASH)
        self.t0 = tw.t
        self.income_day = 0.0
        self.upkeep_day = 0.0
        self.zone_income: dict[str, float] = {}
        self.totals = {"income": 0.0, "upkeep": 0.0, "built": 0.0, "refund": 0.0}
        self.history: deque[dict] = deque(maxlen=240)
        self.log: deque[dict] = deque(maxlen=20)
        self._last_hist = -1e9

    def can_afford(self, amount: float) -> bool:
        return amount <= self.cash

    def spend(self, amount: float, label: str) -> None:
        if amount > self.cash:
            raise ValueError(f"not enough cash: {label} costs ${amount:,.0f}, you have ${max(self.cash, 0):,.0f}")
        self.cash -= amount
        self.totals["built"] += amount
        self._note(f"-${amount:,.0f} {label}")

    def _note(self, text: str) -> None:
        self.log.appendleft({"t": self.tw.t, "clock": self.tw.clock_str(), "text": text})

    def sell(self, cid: int) -> float:
        tw = self.tw
        cell = tw.cell_by_id(cid)
        if cell is None:
            raise KeyError(cid)
        refund = SELL_REFUND * cell.ctype.capex
        tw.remove_cell(cid)
        self.cash += refund
        self.totals["refund"] += refund
        self._note(f"+${refund:,.0f} sold {cell.name}")
        tw.insights.post(f"Sold {cell.name} for ${refund:,.0f}", "info")
        return refund

    def site_upkeep_day(self, c) -> float:
        if c.build_left > 0:
            return 0.0
        return UPKEEP_DAY[c.ctype.key] * (SLEEP_UPKEEP_FACTOR if c.sleeping else 1.0)

    def step(self) -> None:
        tw = self.tw
        zones = tw.insights.zone_kpis
        if not tw.kpis or not zones:
            return
        weights = [max(z["demandMbps"], 1.0) for z in zones]
        total_w = sum(weights)
        scale = tw.growth
        self.zone_income = {z["key"]: CITY_INCOME_DAY * scale * w / total_w * min(1.0, z["satisfaction"]) ** SERVED_EXPONENT
                            for z, w in zip(zones, weights)}
        self.income_day = sum(self.zone_income.values())
        self.upkeep_day = sum(self.site_upkeep_day(c) for c in tw.cells)
        dt = 1.0 / ECON_DAY_S
        self.cash += (self.income_day - self.upkeep_day) * dt
        self.totals["income"] += self.income_day * dt
        self.totals["upkeep"] += self.upkeep_day * dt
        if tw.t - self._last_hist >= HISTORY_EVERY_S:
            self._last_hist = tw.t
            self.history.append({"t": tw.t, "cash": round(self.cash), "income": round(self.income_day), "upkeep": round(self.upkeep_day)})

    def to_json(self) -> dict:
        tw = self.tw
        net = self.income_day - self.upkeep_day
        zk = {z["key"]: z for z in tw.insights.zone_kpis}
        return {
            "cash": round(self.cash),
            "day": round((tw.t - self.t0) / ECON_DAY_S + 1, 2),
            "traffic": round(tw.growth, 2),
            "trendPerDay": round(tw.growth_rate, 3),
            "incomePerDay": round(self.income_day),
            "upkeepPerDay": round(self.upkeep_day),
            "netPerDay": round(net),
            "runwayDays": round(self.cash / -net, 1) if net < 0 and self.cash > 0 else None,
            "totals": {k: round(v) for k, v in self.totals.items()},
            "districts": sorted(
                [{"key": k, "label": zk[k]["label"], "incomePerDay": round(v), "served": round(min(1.0, zk[k]["satisfaction"]), 3)}
                 for k, v in self.zone_income.items() if k in zk],
                key=lambda d: -d["incomePerDay"]),
            "history": list(self.history)[-120:],
            "log": list(self.log)[:10],
            "prices": {"sellRefund": SELL_REFUND, "upkeepDay": UPKEEP_DAY, "buildTimeS": BUILD_TIME_S, "dayLengthS": ECON_DAY_S},
        }
