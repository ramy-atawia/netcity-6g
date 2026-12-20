"""Analytical TE-NDT evaluate API for Paper 2 Alternative 4.

Consistent with papers/paper2/experiments/campaign_freeze.json and the
letter's F_tech / cash / joint feasibility definitions. Self-contained:
no imports from other alternatives.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

FREEZE_PATH = Path(__file__).resolve().parents[1] / "campaign_freeze.json"


def load_freeze(path: Path | None = None) -> dict:
    return json.loads((path or FREEZE_PATH).read_text())


def merge_scenario(freeze: dict, scenario: str) -> dict:
    """Return a deep-ish copy of freeze with scenario_overrides applied."""
    cfg = json.loads(json.dumps(freeze))
    overrides = cfg.get("scenario_overrides", {}).get(scenario, {})
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(cfg.get(key), dict):
            cfg[key] = {**cfg[key], **value}
        else:
            cfg[key] = value
    cfg["_scenario"] = scenario
    return cfg


@dataclass
class Candidate:
    site_id: str
    kind: str
    freq_ghz: float
    build_cost: float
    fixed_opex: float
    p_max_w: float
    bw_mhz: float
    x_m: float
    y_m: float


@dataclass
class TwinState:
    cash: float
    subscribers: float
    installed: set[str]
    day: int = 0
    satisfaction: float = 0.9
    wear: dict[str, float] = field(default_factory=dict)


class AnalyticalTwin:
    """Light analytical stand-in for the TE-NDT referee."""

    # Condition B replaces F_tech output with this fixed score (letter Sec. joint).
    Q_TILDE = 0.90

    def __init__(self, cfg: dict, seed: int = 0):
        self.cfg = cfg
        self.rng = np.random.default_rng(seed)
        self.candidates = self._build_candidates(cfg)
        self.candidate_ids = [c.site_id for c in self.candidates]
        self.by_id = {c.site_id: c for c in self.candidates}
        self.blocks = self._build_blocks(cfg)
        self.slots = int(cfg["slots_per_day"])
        self.horizon = int(cfg["horizon_days"])
        self.caps = cfg["caps"]
        self.prices = cfg["prices"]
        self.churn = cfg["churn"]
        self.rival = cfg["rival"]
        self.demand = cfg["demand"]
        self.power_levels = list(cfg["power_levels"])
        self.spectrum_splits = [list(s) for s in cfg["spectrum_splits"]]
        self.state = self._initial_state(cfg)

    def reset(self, seed: int | None = None) -> None:
        if seed is not None:
            self.rng = np.random.default_rng(seed)
        self.state = self._initial_state(self.cfg)

    def _build_blocks(self, cfg: dict) -> list[tuple[float, float, float]]:
        g = cfg["geometry"]
        n = int(g["n_blocks"])
        side = int(round(math.sqrt(n)))
        if side * side != n:
            side = int(math.ceil(math.sqrt(n)))
        spacing = float(g["block_spacing_m"])
        pop = float(g["population_per_block"])
        blocks = []
        for i in range(n):
            r, c = divmod(i, side)
            blocks.append((c * spacing, r * spacing, pop))
        return blocks

    def _build_candidates(self, cfg: dict) -> list[Candidate]:
        g = cfg["geometry"]
        n_blocks = int(g["n_blocks"])
        side = int(round(math.sqrt(n_blocks)))
        if side * side != n_blocks:
            side = int(math.ceil(math.sqrt(n_blocks)))
        spacing = float(g["block_spacing_m"])
        centers = [(c * spacing, r * spacing) for r in range(side) for c in range(side)]
        cx = spacing * (side - 1) / 2.0
        cy = spacing * (side - 1) / 2.0
        # Macro near centre; small/sub-THz spread across remaining blocks.
        by_dist = sorted(
            range(len(centers)),
            key=lambda i: (centers[i][0] - cx) ** 2 + (centers[i][1] - cy) ** 2,
        )
        # Corners / edges first for densification candidates (spread coverage).
        by_spread = sorted(
            range(len(centers)),
            key=lambda i: -(abs(centers[i][0] - cx) + abs(centers[i][1] - cy)),
        )
        out: list[Candidate] = []
        used: set[int] = set()

        def take(order: list[int], kind: str, n: int, spec: dict) -> None:
            placed = 0
            for i in order:
                if placed >= n:
                    break
                if i in used and kind != "macro":
                    continue
                used.add(i)
                x, y = centers[i]
                # Slight kind offset so co-block macro/small are not identical.
                ox = 8.0 if kind == "small" else (-8.0 if kind == "subthz" else 0.0)
                oy = -8.0 if kind == "small" else (8.0 if kind == "subthz" else 0.0)
                out.append(
                    Candidate(
                        site_id=f"{kind}_{placed}",
                        kind=kind,
                        freq_ghz=float(spec["freq_ghz"]),
                        build_cost=float(spec["build_cost"]),
                        fixed_opex=float(spec["fixed_opex"]),
                        p_max_w=float(spec["p_max_w"]),
                        bw_mhz=float(spec["bw_mhz"]),
                        x_m=float(x + ox),
                        y_m=float(y + oy),
                    )
                )
                placed += 1
            # If grid exhausted, recycle positions.
            while placed < n:
                i = order[placed % len(order)]
                x, y = centers[i]
                out.append(
                    Candidate(
                        site_id=f"{kind}_{placed}",
                        kind=kind,
                        freq_ghz=float(spec["freq_ghz"]),
                        build_cost=float(spec["build_cost"]),
                        fixed_opex=float(spec["fixed_opex"]),
                        p_max_w=float(spec["p_max_w"]),
                        bw_mhz=float(spec["bw_mhz"]),
                        x_m=float(x + 12.0 * placed),
                        y_m=float(y - 12.0 * placed),
                    )
                )
                placed += 1

        take(by_dist, "macro", int(cfg["candidates"]["macro"]["n"]), cfg["candidates"]["macro"])
        take(by_spread, "small", int(cfg["candidates"]["small"]["n"]), cfg["candidates"]["small"])
        take(by_spread, "subthz", int(cfg["candidates"]["subthz"]["n"]), cfg["candidates"]["subthz"])
        return out

    def _initial_state(self, cfg: dict) -> TwinState:
        inst = set(cfg["initial"]["installed"])
        return TwinState(
            cash=float(cfg["initial"]["cash"]),
            subscribers=float(cfg["initial"]["subscribers"]),
            installed=inst,
            day=0,
            satisfaction=0.9,
            wear={sid: 0.0 for sid in inst},
        )

    # ------------------------------------------------------------------ API
    def evaluate(self, x_t: dict[str, Any], *, use_q_tilde: bool = False) -> dict[str, Any]:
        """evaluate(x_t) -> twin scores and feasibility flags.

        Rolls the horizon from a fresh initial state under the proposed plan.
        """
        self.reset()
        try:
            plan = self._normalize_plan(x_t)
        except ValueError as exc:
            return {
                "q": 0.0,
                "energy": 0.0,
                "K": self.state.cash,
                "M": self.state.subscribers,
                "tech_feasible": False,
                "cash_feasible": False,
                "jointly_feasible": False,
                "invalid": True,
                "invalid_reason": str(exc),
                "q_tilde_used": bool(use_q_tilde),
                "days": [],
            }

        days: list[dict] = []
        tech_ok_all = True
        cash_ok_all = True
        q_last = 0.0
        e_last = 0.0

        for day in range(self.horizon):
            day_action = plan["days"][day] if day < len(plan["days"]) else plan["days"][-1]
            day_out = self._step_day(day, day_action, use_q_tilde=use_q_tilde)
            days.append(day_out)
            q_last = day_out["q"]
            e_last = day_out["energy"]
            tech_ok_all = tech_ok_all and day_out["tech_feasible"]
            cash_ok_all = cash_ok_all and day_out["cash_feasible"]

        # Final cash path must stay non-negative (letter eq. bizcon).
        if self.state.cash < 0:
            cash_ok_all = False

        jointly = bool(tech_ok_all and cash_ok_all)
        return {
            "q": float(q_last),
            "energy": float(e_last),
            "K": float(self.state.cash),
            "M": float(self.state.subscribers),
            "tech_feasible": bool(tech_ok_all),
            "cash_feasible": bool(cash_ok_all),
            "jointly_feasible": jointly,
            "invalid": False,
            "q_tilde_used": bool(use_q_tilde),
            "days": days,
            "mean_q": float(np.mean([d["q"] for d in days])) if days else 0.0,
            "min_cash": float(min((d["K_end"] for d in days), default=self.state.cash)),
        }

    def evaluate_condition_b_proxy(self, x_t: dict[str, Any]) -> dict[str, Any]:
        """Cash search under fixed q̃ (Condition B selection filter)."""
        return self.evaluate(x_t, use_q_tilde=True)

    # --------------------------------------------------------------- plan I/O
    def _normalize_plan(self, x_t: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(x_t, dict):
            raise ValueError("x_t must be a dict")
        if "days" in x_t:
            days_in = x_t["days"]
            if not isinstance(days_in, list) or not days_in:
                raise ValueError("days must be a non-empty list")
            days = [self._normalize_day(d) for d in days_in]
            # Pad / trim to horizon.
            while len(days) < self.horizon:
                days.append(dict(days[-1]))
            return {"days": days[: self.horizon]}

        # Compact form: one slow build map + radio policy repeated every day.
        day0 = self._normalize_day(x_t)
        return {"days": [day0 for _ in range(self.horizon)]}

    def _normalize_day(self, d: dict[str, Any]) -> dict[str, Any]:
        build = d.get("build", d.get("b", {}))
        if not isinstance(build, dict):
            raise ValueError("build must be a dict of site_id -> {-1,0,1}")
        clean_build = {}
        for sid, val in build.items():
            if sid not in self.by_id:
                raise ValueError(f"unknown site_id {sid}")
            v = int(val)
            if v not in (-1, 0, 1):
                raise ValueError(f"build[{sid}] must be -1, 0, or 1")
            if v != 0:
                clean_build[sid] = v

        power = float(d.get("power_frac", d.get("p", self.power_levels[-1])))
        if power not in self.power_levels:
            # Snap to nearest allowed level.
            power = min(self.power_levels, key=lambda x: abs(x - power))

        split = d.get("spectrum_split", d.get("s", self.spectrum_splits[0]))
        split = [float(x) for x in split]
        if len(split) != 2 or abs(sum(split) - 1.0) > 1e-6:
            raise ValueError("spectrum_split must be two nonneg shares summing to 1")

        hyst = float(d.get("hysteresis_db", d.get("h", 3.0)))
        ttt = float(d.get("ttt_s", 0.16))
        return {
            "build": clean_build,
            "power_frac": power,
            "spectrum_split": split,
            "hysteresis_db": hyst,
            "ttt_s": ttt,
        }

    # -------------------------------------------------------------- day step
    def _step_day(self, day: int, action: dict, *, use_q_tilde: bool) -> dict:
        st = self.state
        # Apply builds / removals subject to cash-on-hand for CAPEX.
        capex = 0.0
        salvage = 0.0
        alpha = float(self.prices["salvage_alpha"])
        pending_add: list[str] = []
        pending_rem: list[str] = []
        for sid, flag in action["build"].items():
            if flag == 1 and sid not in st.installed:
                pending_add.append(sid)
                capex += self.by_id[sid].build_cost
            elif flag == -1 and sid in st.installed:
                pending_rem.append(sid)
                salvage += alpha * self.by_id[sid].build_cost

        can_afford_build = capex <= st.cash + 1e-9
        if can_afford_build:
            for sid in pending_add:
                st.installed.add(sid)
                st.wear.setdefault(sid, 0.0)
            for sid in pending_rem:
                st.installed.discard(sid)
                st.wear.pop(sid, None)
            i_plus, i_minus = capex, salvage
        else:
            # Letter: I^+ <= K_t; unpaid builds are not installed.
            i_plus, i_minus = 0.0, salvage
            for sid in pending_rem:
                st.installed.discard(sid)
                st.wear.pop(sid, None)
            can_afford_build = False

        tech = self._tech_day(day, action)
        q_true = tech["q"]
        energy = tech["energy"]
        r_ho = tech["r_ho"]

        q_for_cash = self.Q_TILDE if use_q_tilde else q_true
        q_riv = self._rival_q(day)
        bytes_per = self._bytes_per_sub(day)

        # Revenue uses served-demand score (letter eq. revenue).
        rho = float(self.prices["rho"])
        # Scale: freeze rho is small; treat as $/sub/day when q=1 (campaign units).
        revenue = rho * st.subscribers * q_for_cash * (bytes_per / 1e9)

        eta = float(self.prices["eta_per_j"])
        opex = 0.0
        for sid in st.installed:
            c = self.by_id[sid]
            wear = st.wear.get(sid, 0.0)
            maint = 10.0 * wear
            e_n = energy / max(len(st.installed), 1)
            opex += c.fixed_opex + eta * e_n + maint
        # Rent / backhaul proxy: grows with densification (Open-RAN cost split).
        opex += 220.0 * len(st.installed)

        k_start = st.cash
        k_end = k_start + revenue - opex - i_plus + i_minus

        # Churn / market flows (letter eq. churn).
        delta_scale = float(self.churn["delta_m_scale"])
        steep = float(self.churn["logistic_steepness"])
        gap = q_for_cash - q_riv
        # Positive gap -> net gain from rivals.
        delta_m = delta_scale * (1.0 / (1.0 + math.exp(-steep * gap)) - 0.5) * 2.0
        n_plus = float(self.churn["new_market_per_day"])
        n_minus = float(self.churn["exit_per_day"])
        m_next = max(0.0, st.subscribers + delta_m + n_plus - n_minus)

        st.satisfaction = 0.7 * st.satisfaction + 0.3 * q_true
        for sid in st.installed:
            st.wear[sid] = min(5.0, st.wear.get(sid, 0.0) + 0.02 * (energy / max(1.0, 1e8)))

        # Technical constraints (letter eq. techcon): radio only.
        tech_feasible = (
            q_true >= float(self.caps["q_min"])
            and energy <= float(self.caps["e_max_j"])
            and r_ho <= float(self.caps["r_ho_max"])
        )
        # Cash constraints (letter eq. bizcon): afford builds today; path stays nonnegative.
        cash_feasible = bool(can_afford_build and k_end >= 0.0)

        st.cash = k_end
        st.subscribers = m_next
        st.day = day + 1

        return {
            "day": day,
            "q": float(q_true),
            "q_for_cash": float(q_for_cash),
            "energy": float(energy),
            "r_ho": float(r_ho),
            "K_start": float(k_start),
            "K_end": float(k_end),
            "M": float(m_next),
            "revenue": float(revenue),
            "opex": float(opex),
            "capex": float(i_plus),
            "tech_feasible": bool(tech_feasible),
            "cash_feasible": bool(cash_feasible),
            "installed": sorted(st.installed),
        }

    def _rival_q(self, day: int) -> float:
        a = float(self.rival["q_riv_start"])
        b = float(self.rival["q_riv_end"])
        if self.horizon <= 1:
            return b
        return a + (b - a) * day / (self.horizon - 1)

    def _bytes_per_sub(self, day: int) -> float:
        a = float(self.demand["bytes_per_sub_day_start"])
        b = float(self.demand["bytes_per_sub_day_end"])
        if self.horizon <= 1:
            return b
        return a + (b - a) * day / (self.horizon - 1)

    def _tech_day(self, day: int, action: dict) -> dict:
        """Analytical PHY/MAC stand-in: path loss + Shannon + EARTH energy."""
        installed = [self.by_id[s] for s in sorted(self.state.installed)]
        if not installed:
            return {"q": 0.0, "energy": 0.0, "r_ho": 1.0}

        power_frac = float(action["power_frac"])
        split = action["spectrum_split"]
        urllc_share = float(split[0])
        embb_share = float(split[1])

        noise_w_per_hz = 10 ** ((-174.0 - 30.0) / 10.0)  # W/Hz
        # Mild shadowing; frozen by twin rng stream for the day.
        shadow = self.rng.normal(0.0, 2.0, size=len(self.blocks))

        bytes_per = self._bytes_per_sub(day)
        total_pop = sum(b[2] for b in self.blocks)
        m = self.state.subscribers
        # Same-channel interference weight: macros interfere strongly;
        # small/sub-THz reuse orthogonal-ish carriers → weaker cross-tier.
        inter_scale = {"macro": 0.45, "small": 0.12, "subthz": 0.05}

        # Pass 1: association + per-block link metrics.
        block_rows: list[dict] = []
        demand_bits = 0.0
        for bi, (bx, by, pop) in enumerate(self.blocks):
            block_subs = m * (pop / total_pop)
            block_demand = block_subs * bytes_per * 8.0  # bits / day
            demand_bits += block_demand

            best_sid = None
            best_rsrp = -1e99
            sins: dict[str, tuple] = {}
            for c in installed:
                d = max(1.0, math.hypot(bx - c.x_m, by - c.y_m))
                pl_db = self._path_loss_db(d, c.freq_ghz, c.kind) + shadow[bi]
                tx_w = c.p_max_w * power_frac
                # Bias association toward local capacity (antenna gain / beam proxy).
                ag_db = {"macro": 5.0, "small": 12.0, "subthz": 18.0}[c.kind]
                rsrp = 10 * math.log10(max(tx_w, 1e-15)) - pl_db + ag_db
                # Coverage radius proxy: mmWave/sub-THz drop fast outside cell.
                if c.kind == "subthz" and d > 80.0:
                    rsrp -= 35.0
                elif c.kind == "small" and d > 130.0:
                    rsrp -= 18.0
                elif c.kind == "macro" and d > 160.0:
                    rsrp -= 8.0
                sins[c.site_id] = (rsrp, d, c, tx_w, pl_db)
                if rsrp > best_rsrp:
                    best_rsrp = rsrp
                    best_sid = c.site_id
            assert best_sid is not None
            rsrp_s, _d_s, c_s, _tx_w, _pl = sins[best_sid]

            inter_w = 0.0
            for sid, (rsrp_i, _, c_i, _, _) in sins.items():
                if sid == best_sid:
                    continue
                scale = inter_scale[c_i.kind] * (0.5 if c_i.kind != c_s.kind else 1.0)
                inter_w += scale * (10 ** (rsrp_i / 10.0))

            bw_hz = c_s.bw_mhz * 1e6
            bw_u = bw_hz * urllc_share
            bw_e = bw_hz * embb_share
            noise_u = noise_w_per_hz * max(bw_u, 1.0)
            noise_e = noise_w_per_hz * max(bw_e, 1.0)
            sig_w = 10 ** (rsrp_s / 10.0)
            sinr_u = sig_w / (noise_u + inter_w + 1e-15)
            sinr_e = sig_w / (noise_e + inter_w + 1e-15)
            se_u = math.log2(1.0 + sinr_u)
            se_e = math.log2(1.0 + sinr_e)
            # Overhead / TDD / control; demand growth makes sparse sites miss q_min.
            air = 0.10
            rate_bps = air * (bw_u * se_u + bw_e * se_e)
            # Load will reduce SE later; pre-score latency at offered SINR.
            lat_ms = 1.5 + 22.0 / max(se_u, 1e-3) + 8.0 * max(0.0, 0.6 - urllc_share)
            sinr_ok = sinr_u >= 0.5  # ~ -3 dB floor
            rate_ok = rate_bps >= float(self.caps["rate_urllc_mbps"]) * 1e6
            lat_ok = lat_ms <= float(self.caps["latency_ms"])
            day_cap = rate_bps * 86400.0 if (sinr_ok and rate_ok and lat_ok) else 0.0
            block_rows.append(
                {
                    "sid": best_sid,
                    "demand": block_demand,
                    "cap": day_cap,
                    "ok": bool(day_cap > 0.0),
                }
            )

        # Pass 2: each site's pipe is the SUM of association link caps only if
        # they were orthogonal; analytically they share one carrier → use MEAN
        # link cap as the site pipe (one scheduler).
        site_demand: dict[str, float] = {c.site_id: 0.0 for c in installed}
        site_cap_sum: dict[str, float] = {c.site_id: 0.0 for c in installed}
        assoc_n = {c.site_id: 0 for c in installed}
        for row in block_rows:
            site_demand[row["sid"]] += row["demand"]
            site_cap_sum[row["sid"]] += row["cap"]
            assoc_n[row["sid"]] += 1
        site_cap = {
            sid: (site_cap_sum[sid] / max(assoc_n[sid], 1)) for sid in site_cap_sum
        }

        served_bits = 0.0
        load_by_site = {c.site_id: 0.0 for c in installed}
        for row in block_rows:
            sid = row["sid"]
            dem_s = site_demand[sid]
            if dem_s <= 0 or row["cap"] <= 0 or site_cap[sid] <= 0:
                served = 0.0
            else:
                share = row["demand"] / dem_s
                # Site pipe shared; also cannot exceed this block's own link.
                served = min(row["demand"], site_cap[sid] * share, row["cap"])
            served_bits += served
            load_by_site[sid] += 0.0 if row["demand"] <= 0 else served / row["demand"]

        q = 0.0 if demand_bits <= 0 else float(np.clip(served_bits / demand_bits, 0.0, 1.0))

        energy = 0.0
        t_day = 86400.0
        for c in installed:
            n = max(assoc_n[c.site_id], 1)
            load = min(1.0, load_by_site[c.site_id] / n)
            if c.kind == "macro":
                p0, delta = 130.0, 4.7
            elif c.kind == "small":
                p0, delta = 32.0, 4.0
            else:
                p0, delta = 12.0, 3.5
            p_tx = c.p_max_w * power_frac
            p_in = p0 + delta * load * p_tx
            energy += p_in * t_day

        hyst = float(action["hysteresis_db"])
        ttt = float(action["ttt_s"])
        r_ho = float(np.clip(0.35 * math.exp(-0.35 * hyst) * math.exp(-3.0 * ttt), 0.0, 1.0))
        r_ho = float(np.clip(r_ho + 0.012 * max(0, len(installed) - 2), 0.0, 1.0))

        return {"q": q, "energy": energy, "r_ho": r_ho}

    @staticmethod
    def _path_loss_db(d_m: float, freq_ghz: float, kind: str) -> float:
        """Compact TR 38.901-inspired path loss (NLOS-leaning analytical)."""
        d = max(d_m, 1.0)
        # UMa/UMi-like: steeper distance exponent than free space.
        pl = 28.0 + 22.0 * math.log10(d) + 20.0 * math.log10(freq_ghz)
        if kind == "macro":
            pl += 12.0 + 0.02 * d
        elif kind == "small":
            pl += 18.0 + 0.04 * d
        else:  # subthz
            pl += 28.0 + 0.12 * d
        return pl
