"""Operator economy: cash, revenue from served users, running costs and the return on every build.

Time is compressed: one operating day lasts ECON_DAY_S simulated seconds, so returns arrive within a play
session. Revenue comes from subscribers weighted by how well each district, the URLLC contracts and the IoT
fleet are served. Subscribers grow when service is good and churn when it is not, and more subscribers mean
more traffic, so the network has to keep growing. All figures are game assumptions, not market data.
"""

from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING

from .actions import mutate_cells
from .ran.cells import CELL_TYPES

if TYPE_CHECKING:
    from .engine import Twin

ECON_DAY_S = 180.0
START_CASH = 220_000
BASE_SUBS = 30_000
SUBS_CEILING = 80_000
ORGANIC_GROWTH = 0.10
ARPU_DAY = {"eMBB": 3.5, "URLLC": 1.3, "mMTC": 0.5}  # per subscriber per day at perfect service
URLLC_SLA = 0.85
URLLC_PENALTY = 0.35
SAT_EXPONENT = 4.0
SITE_OPEX_DAY = {"macro": 2_800, "small": 800, "subthz": 550}
SLEEP_OPEX_FACTOR = 0.45
ENERGY_PRICE = 0.20
ENERGY_SCALE = 150.0
AGENT_FEE_DAY = 250
AGENT_ENABLE_FEE = 12_000
REPAIR_FEE = 5_000
BUILD_TIME_S = {"macro": 40.0, "small": 20.0, "subthz": 12.0}
MIMO_COST = {"macro": 60_000, "small": 20_000, "subthz": 12_000}
MIMO_DB = 3.0
MIMO_MAX_DB = 6.0
SELL_REFUND = 0.5
EMA = 0.08
HISTORY_EVERY_S = 6.0
BANKRUPT_CASH = -60_000
PROJECTION_DAYS = 30


class Economy:
    def __init__(self, tw: "Twin") -> None:
        self.tw = tw
        self.cash = float(START_CASH)
        self.subs = float(BASE_SUBS)
        self.q = 0.85
        self.mix = {"eMBB": 0.85, "URLLC": 0.95, "mMTC": 0.98}
        self.t0 = tw.t
        self.revenue_day = 0.0
        self.opex_day = 0.0
        self.totals = {"revenue": {"eMBB": 0.0, "URLLC": 0.0, "mMTC": 0.0}, "penalty": 0.0,
                       "opex": {"sites": 0.0, "energy": 0.0, "licences": 0.0}, "capex": {"build": 0.0, "upgrade": 0.0, "licence": 0.0, "repair": 0.0},
                       "refund": 0.0}
        self.zone_revenue: dict[str, float] = {}
        self.by_slice: dict[str, float] = {s: 0.0 for s in ARPU_DAY}
        self.assets: dict[int, dict] = {}
        self.history: deque[dict] = deque(maxlen=240)
        self._last_hist = -1e9
        self.log: deque[dict] = deque(maxlen=30)
        for c in tw.cells:
            self._register(c, c.ctype.capex, sunk=True)

    # ------------------------------------------------------------------ spending
    @property
    def bankrupt(self) -> bool:
        return self.cash < BANKRUPT_CASH

    def can_afford(self, amount: float) -> bool:
        return amount <= self.cash

    def spend(self, kind: str, amount: float, label: str) -> None:
        if amount > self.cash:
            raise ValueError(f"not enough cash: {label} costs ${amount:,.0f}, you have ${max(self.cash, 0):,.0f}")
        self.cash -= amount
        self.totals["capex"][kind] += amount
        self._note(f"-${amount:,.0f} {label}")

    def _note(self, text: str) -> None:
        self.log.appendleft({"t": self.tw.t, "clock": self.tw.clock_str(), "text": text})

    def _register(self, cell, paid: float, sunk: bool = False) -> None:
        self.assets[cell.cid] = {"capex": float(paid), "sunk": sunk, "since": self.tw.t, "revenue": 0.0, "opex": 0.0,
                                 "projected": None, "upgrades": 0}

    def on_build(self, cell, paid: float) -> None:
        self._register(cell, paid)

    def on_remove(self, cid: int) -> None:
        self.assets.pop(cid, None)

    def upgrade_cost(self, cell) -> int:
        return MIMO_COST[cell.ctype.key]

    def upgrade(self, cid: int) -> dict:
        tw = self.tw
        cell = tw.cell_by_id(cid)
        if cell is None:
            raise KeyError(cid)
        if cell.tx_boost_db >= MIMO_MAX_DB - 1e-9:
            raise ValueError("this site already has the maximum massive-MIMO upgrade")
        cost = self.upgrade_cost(cell)
        self.spend("upgrade", cost, f"MIMO upgrade on {cell.name}")
        cell.tx_boost_db += MIMO_DB
        tw.topology_version += 1
        a = self.assets.setdefault(cid, {"capex": 0.0, "sunk": False, "since": tw.t, "revenue": 0.0, "opex": 0.0, "projected": None, "upgrades": 0})
        a["capex"] += cost
        a["upgrades"] += 1
        tw.insights.post(f"Upgraded {cell.name} with massive MIMO (+{MIMO_DB:.0f} dB)", "good")
        return cell.to_json()

    def sell(self, cid: int) -> float:
        tw = self.tw
        cell = tw.cell_by_id(cid)
        if cell is None:
            raise KeyError(cid)
        a = self.assets.get(cid)
        refund = SELL_REFUND * (a["capex"] if a else cell.ctype.capex)
        tw.remove_cell(cid)
        self.cash += refund
        self.totals["refund"] += refund
        self._note(f"+${refund:,.0f} sold {cell.name}")
        tw.insights.post(f"Sold {cell.name} for ${refund:,.0f}", "info")
        return refund

    def license_agent(self, agent) -> None:
        """Enabling an AI agent costs a one-time fee; the daily licence is billed while it is on."""
        if not agent.enabled:
            self.spend("licence", AGENT_ENABLE_FEE, f"{agent.key} agent licence")

    def repair_fee(self, cell) -> None:
        self.spend("repair", REPAIR_FEE, f"repair crew for {cell.name}")

    # ------------------------------------------------------------------ opex
    def site_opex_day(self, c) -> float:
        base = SITE_OPEX_DAY[c.ctype.key] * (1 + 0.15 * c.tx_boost_db / MIMO_DB)
        if c.build_left > 0:
            return 0.0
        return base * (SLEEP_OPEX_FACTOR if c.sleeping else 1.0)

    def energy_day(self) -> float:
        return float(self.tw.kpis.get("powerKw", 0.0)) * 24 * ENERGY_PRICE * ENERGY_SCALE

    def licences_day(self) -> float:
        return AGENT_FEE_DAY * sum(1 for a in self.tw.agents if a.enabled)

    # ------------------------------------------------------------------ revenue
    def _rates(self) -> tuple[float, dict, dict]:
        """Instantaneous revenue per day, by slice and by zone."""
        k = self.tw.kpis
        zones = self.tw.insights.zone_kpis
        weights = [max(z["demandMbps"], 1.0) for z in zones] or [1.0]
        total_w = sum(weights)
        embb_f = 0.0
        zone_f: dict[str, float] = {}
        for z, w in zip(zones, weights):
            f = min(1.0, z["satisfaction"]) ** SAT_EXPONENT
            zone_f[z["key"]] = f
            embb_f += w / total_w * f
        urllc_sla = float(k.get("urllcSla", 1.0))
        urllc_f = urllc_sla * (1 - URLLC_PENALTY if urllc_sla < URLLC_SLA else 1.0)
        mmtc_f = float(k.get("connectedPct", 1.0))
        self.mix = {"eMBB": embb_f, "URLLC": urllc_f, "mMTC": mmtc_f}
        by_slice = {s: self.subs * ARPU_DAY[s] * f for s, f in self.mix.items()}
        penalty = self.subs * ARPU_DAY["URLLC"] * urllc_sla * URLLC_PENALTY if urllc_sla < URLLC_SLA else 0.0
        by_zone = {key: self.subs * ARPU_DAY["eMBB"] * zone_f[key] * w / total_w for (key, w) in zip(zone_f, weights)}
        return sum(by_slice.values()), by_slice, {"zones": by_zone, "penalty": penalty}

    def step(self) -> None:
        tw = self.tw
        k = tw.kpis
        if not k or not tw.insights.zone_kpis:
            return
        dt = 1.0 / ECON_DAY_S
        gross, by_slice, extra = self._rates()
        self.revenue_day = gross
        self.zone_revenue = extra["zones"]
        self.by_slice = by_slice
        site_day = sum(self.site_opex_day(c) for c in tw.cells)
        energy_day = self.energy_day()
        lic_day = self.licences_day()
        self.opex_day = site_day + energy_day + lic_day
        for s, v in by_slice.items():
            self.totals["revenue"][s] += v * dt
        self.totals["penalty"] += extra["penalty"] * dt
        self.totals["opex"]["sites"] += site_day * dt
        self.totals["opex"]["energy"] += energy_day * dt
        self.totals["opex"]["licences"] += lic_day * dt
        self.cash += (gross - self.opex_day) * dt

        thr_total = sum(c.throughput_mbps for c in tw.cells) or 1.0
        for c in tw.cells:
            a = self.assets.get(c.cid)
            if a is not None:
                a["revenue"] += gross * c.throughput_mbps / thr_total * dt
                a["opex"] += self.site_opex_day(c) * dt

        self.q = (1 - EMA) * self.q + EMA * (0.5 * min(1.0, k["satisfaction"]) + 0.25 * k["embbSla"] + 0.25 * k["urllcSla"])
        growth = max(-0.05, min(0.12, ORGANIC_GROWTH + 0.10 * (self.q - 0.88) / 0.15))
        headroom = max(0.0, 1 - self.subs / SUBS_CEILING) if growth > 0 else 1.0
        self.subs = max(5_000.0, self.subs * (1 + growth * headroom * dt))
        tw.demand_scale = max(0.8, min(2.2, 1 + (self.subs / BASE_SUBS - 1)))
        # recorded so that a fork replaying earlier ticks sees the same traffic the live city did
        tw.demand_track[int(tw.t) + 1] = tw.demand_scale
        tw.demand_track.pop(int(tw.t) - 1500, None)

        if tw.t - self._last_hist >= HISTORY_EVERY_S:
            self._last_hist = tw.t
            self.history.append({"t": tw.t, "cash": round(self.cash), "revenue": round(gross), "opex": round(self.opex_day),
                                 "subs": round(self.subs), "q": round(self.q, 3)})

    # ------------------------------------------------------------------ projections
    def project(self, capex: float, d_sat: float, d_power_w: float = 0.0, extra_opex_day: float = 0.0, rel_unc: float = 0.5) -> dict:
        """Expected daily return of a change that lifts satisfaction by d_sat (a fraction of demand)."""
        sat = max(float(self.tw.kpis.get("satisfaction", 0.8)), 0.3)
        embb_part = self.revenue_day * ARPU_DAY["eMBB"] * self.mix["eMBB"] / max(
            sum(ARPU_DAY[s] * self.mix[s] for s in ARPU_DAY), 1e-9)
        gain = embb_part * SAT_EXPONENT * d_sat / sat
        opex = extra_opex_day + d_power_w / 1000 * 24 * ENERGY_PRICE * ENERGY_SCALE
        net = gain - opex
        lo, hi = net - abs(gain) * rel_unc, net + abs(gain) * rel_unc

        def payback(n: float) -> float | None:
            return round(capex / n, 1) if n > 0 and capex > 0 else (0.0 if capex <= 0 and n >= 0 else None)

        return {"capex": round(capex), "gainPerDay": round(gain), "opexPerDay": round(opex), "netPerDay": round(net),
                "netLow": round(lo), "netHigh": round(hi), "paybackDays": payback(net),
                "paybackBestDays": payback(hi), "paybackWorstDays": payback(lo),
                "roi30": round((net * PROJECTION_DAYS - capex) / capex, 2) if capex > 0 else None,
                "satGainPts": round(d_sat * 100, 2)}

    def project_candidate(self, c) -> dict | None:
        est = c.best_estimate()
        if est is None:
            return None
        _, r = est
        d_sat = r["delta"].get("satisfaction", 0.0)
        obj = r["objective"]
        rel = max(0.15, min(1.0, r["ci"] / max(abs(obj), 1.0)))
        extra = 0.0
        acts = c.action["actions"] if c.action["type"] == "combo" else [c.action]
        for a in acts:
            if a["type"] == "add_cell":
                extra += SITE_OPEX_DAY[a["cellType"]]
            elif a["type"] == "enable_agent":
                extra += AGENT_FEE_DAY
            elif a["type"] == "disable_agent":
                extra -= AGENT_FEE_DAY
        return self.project(c.capex + sum(AGENT_ENABLE_FEE for a in acts if a["type"] == "enable_agent"),
                            d_sat, r["delta"].get("powerW", 0.0), extra, rel)

    def preview(self, kind: str, ctype: str | None, x: float | None, y: float | None, cid: int | None) -> dict:
        tw = self.tw
        base = tw.advisor.what_if()
        if kind == "build":
            if ctype not in CELL_TYPES or x is None or y is None:
                raise ValueError("type, x and y are required")
            action = {"type": "add_cell", "cellType": ctype, "x": float(x), "y": float(y)}
            alt = tw.advisor.what_if(lambda cells: mutate_cells(tw, action, cells, -50))
            capex, opex = CELL_TYPES[ctype].capex, SITE_OPEX_DAY[ctype]
        elif kind == "upgrade":
            cell = tw.cell_by_id(cid if cid is not None else -1)
            if cell is None:
                raise KeyError(cid)

            def boost(cells):
                for c in cells:
                    if c.cid == cell.cid:
                        c.tx_boost_db += MIMO_DB

            alt = tw.advisor.what_if(boost)
            capex, opex = self.upgrade_cost(cell), SITE_OPEX_DAY[cell.ctype.key] * 0.15
        else:
            raise ValueError("unknown preview kind")
        d = max(base["demand"], 1e-9)
        out = self.project(capex, (alt["served"] - base["served"]) / d, alt["power"] - base["power"], opex, 0.5)
        out["affordable"] = self.can_afford(capex)
        out["deltaServedMbps"] = round(alt["served"] - base["served"], 1)
        return out

    # ------------------------------------------------------------------ output
    def to_json(self) -> dict:
        tw = self.tw
        net = self.revenue_day - self.opex_day
        names = {z["key"]: z["label"] for z in tw.insights.zone_kpis}
        assets = []
        for cid, a in self.assets.items():
            c = tw.cell_by_id(cid)
            if c is None:
                continue
            realized = a["revenue"] - a["opex"]
            assets.append({"id": cid, "name": c.name, "type": c.ctype.key, "capex": round(a["capex"]), "sunk": a["sunk"],
                           "revenue": round(a["revenue"]), "opex": round(a["opex"]), "net": round(realized),
                           "paidBackPct": round(realized / a["capex"], 2) if a["capex"] > 0 else None,
                           "projected": a["projected"], "ageDays": round((tw.t - a["since"]) / ECON_DAY_S, 2),
                           "sellValue": round(SELL_REFUND * a["capex"])})
        return {
            "cash": round(self.cash), "subs": round(self.subs), "subsBase": BASE_SUBS, "subsCeiling": SUBS_CEILING,
            "day": round((tw.t - self.t0) / ECON_DAY_S + 1, 2), "dayLengthS": ECON_DAY_S,
            "revenuePerDay": round(self.revenue_day), "opexPerDay": round(self.opex_day), "netPerDay": round(net),
            "runwayDays": round(self.cash / -net, 1) if net < 0 and self.cash > 0 else None,
            "bankrupt": self.bankrupt, "quality": round(self.q, 3), "demandScale": round(tw.demand_scale, 2),
            "mix": {k: round(v, 3) for k, v in self.mix.items()},
            "bySlice": {k: round(v) for k, v in self.by_slice.items()},
            "totals": {"revenue": {k: round(v) for k, v in self.totals["revenue"].items()}, "penalty": round(self.totals["penalty"]),
                       "opex": {k: round(v) for k, v in self.totals["opex"].items()},
                       "capex": {k: round(v) for k, v in self.totals["capex"].items()}, "refund": round(self.totals["refund"])},
            "zones": sorted([{"key": k, "label": names.get(k, k), "revenuePerDay": round(v)} for k, v in self.zone_revenue.items()],
                            key=lambda z: -z["revenuePerDay"]),
            "assets": sorted(assets, key=lambda a: -a["net"]),
            "history": list(self.history)[-120:],
            "log": list(self.log)[:12],
            "prices": {"upgrade": MIMO_COST, "upgradeDb": MIMO_DB, "agentEnable": AGENT_ENABLE_FEE, "agentDaily": AGENT_FEE_DAY,
                       "repair": REPAIR_FEE, "sellRefund": SELL_REFUND, "siteOpexDay": SITE_OPEX_DAY, "buildTimeS": BUILD_TIME_S},
        }

