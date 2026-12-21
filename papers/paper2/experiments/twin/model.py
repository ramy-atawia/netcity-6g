"""One technical map and one cash map. Fidelity is a flag, not a second model."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

NOISE_W_PER_HZ = 10 ** ((-174.0 - 30.0) / 10.0)


def _side(n_blocks: int) -> int:
    side = int(round(math.sqrt(n_blocks)))
    if side * side != n_blocks:
        raise ValueError(f"n_blocks must be a square, got {n_blocks}")
    return side


@dataclass
class Site:
    site_id: str
    kind: str
    x_m: float
    y_m: float
    freq_ghz: float
    build_cost: float
    fixed_opex: float
    p_max_w: float
    bw_hz: float
    p0_w: float
    delta_p: float
    sigma_shadow_db: float
    blockage_extra_db: float


def build_layout(cfg: dict) -> tuple[list[Site], np.ndarray, np.ndarray]:
    g = cfg["geometry"]
    side = _side(int(g["n_blocks"]))
    spacing = float(g["block_spacing_m"])
    pop = float(g["population_per_block"])
    xs = np.arange(side) * spacing
    blocks = np.array([(x, y) for y in xs for x in xs], dtype=float)
    population = np.full(len(blocks), pop, dtype=float)
    cands = cfg["candidates"]
    sites: list[Site] = []

    def add(kind: str, idx: int, x: float, y: float) -> None:
        spec = cands[kind]
        sites.append(
            Site(
                site_id=f"{kind}_{idx}",
                kind=kind,
                x_m=float(x),
                y_m=float(y),
                freq_ghz=float(spec["freq_ghz"]),
                build_cost=float(spec["build_cost"]),
                fixed_opex=float(spec["fixed_opex"]),
                p_max_w=float(spec["p_max_w"]),
                bw_hz=float(spec["bw_mhz"]) * 1e6,
                p0_w=float(spec["p0_w"]),
                delta_p=float(spec["delta_p"]),
                sigma_shadow_db=float(spec["sigma_shadow_db"]),
                blockage_extra_db=float(spec["blockage_extra_db"]),
            )
        )

    center = (side - 1) * spacing / 2.0
    add("macro", 0, center, center)
    corners = [(xs[0], xs[0]), (xs[-1], xs[0]), (xs[0], xs[-1]), (xs[-1], xs[-1])]
    for i, (x, y) in enumerate(corners[: int(cands["small"]["n"])]):
        add("small", i, x, y)
    edges = [(xs[0], center), (center, xs[0]), (xs[-1], center), (center, xs[-1])]
    for i, (x, y) in enumerate(edges[: int(cands["subthz"]["n"])]):
        add("subthz", i, x, y)
    return sites, blocks, population


def candidate_grid(sites: list[Site], cfg: dict) -> dict[str, np.ndarray]:
    installed = set(cfg["initial"]["installed"])
    optional = [i for i, s in enumerate(sites) if s.site_id not in installed]
    n_opt = len(optional)
    n_mask = 1 << n_opt
    powers = np.asarray(cfg["power_levels"], dtype=float)
    splits = np.asarray(cfg["spectrum_splits"], dtype=float)
    n = n_mask * len(powers) * len(splits)
    on = np.zeros((n, len(sites)), dtype=bool)
    base = np.zeros(len(sites), dtype=bool)
    for i, s in enumerate(sites):
        if s.site_id in installed:
            base[i] = True
    p_frac = np.zeros(n, dtype=float)
    spec = np.zeros((n, 2), dtype=float)
    k = 0
    for mask in range(n_mask):
        row = base.copy()
        for b, idx in enumerate(optional):
            if mask & (1 << b):
                row[idx] = True
        for pf in powers:
            for sp in splits:
                on[k] = row
                p_frac[k] = pf
                spec[k] = sp
                k += 1
    return {"on": on, "p_frac": p_frac, "spec": spec, "optional_index": np.array(optional)}


class Twin:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.sites, self.blocks, self.population = build_layout(cfg)
        self.grid = candidate_grid(self.sites, cfg)
        self.n = int(self.grid["on"].shape[0])
        dist = np.hypot(
            self.blocks[None, :, 0] - np.array([s.x_m for s in self.sites])[:, None],
            self.blocks[None, :, 1] - np.array([s.y_m for s in self.sites])[:, None],
        )
        knobs = cfg["radio_knobs"]
        self.dist_m = np.maximum(dist, float(knobs.get("min_link_m", 1.0)))
        self._build_pathloss(knobs)

    def _build_pathloss(self, knobs: dict) -> None:
        freq = np.array([s.freq_ghz for s in self.sites])[:, None]
        d = self.dist_m
        d1 = float(knobs["los_d1_m"])
        d2 = float(knobs["los_d2_m"])
        extra = float(knobs["nlos_exponent_extra"])
        pl_los = 32.4 + 20.0 * np.log10(freq) + 21.0 * np.log10(d)
        pl_nlos = 32.4 + 20.0 * np.log10(freq) + (21.0 + extra) * np.log10(d)
        self.umi_site = np.zeros(len(self.sites), dtype=bool)
        if knobs.get("pl_model") != "umi":
            self.p_los = np.minimum(1.0, (d1 / d) * (1.0 - np.exp(-d / d2)) + np.exp(-d / d2))
            self.pl_los_db = pl_los
            self.pl_nlos_db = pl_nlos
            return

        # 3GPP TR 38.901 UMi-Street Canyon, the optional channel AODT names.
        # Applied only below 100 GHz. Sub-THz keeps the exponent model.
        h_bs = float(knobs.get("h_bs_m", 2.5))
        h_ut = float(knobs.get("h_ut_m", 1.5))
        d2_umi = float(knobs.get("los_d2_umi_m", 36.0))
        umi = (freq[:, 0] <= 100.0)
        self.umi_site = umi
        d2_site = np.where(umi[:, None], d2_umi, d2)
        self.p_los = np.minimum(1.0, (d1 / d) * (1.0 - np.exp(-d / d2_site)) + np.exp(-d / d2_site))
        d3 = np.sqrt(d ** 2 + (h_bs - h_ut) ** 2)
        h_bs_e = h_bs - 1.0
        h_ut_e = h_ut - 1.0
        d_bp = 4.0 * h_bs_e * h_ut_e * (freq * 1e9) / 299_792_458.0
        pl1 = 32.4 + 21.0 * np.log10(d3) + 20.0 * np.log10(freq)
        pl2 = (
            32.4
            + 40.0 * np.log10(d3)
            + 20.0 * np.log10(freq)
            - 9.5 * np.log10(d_bp ** 2 + (h_bs - h_ut) ** 2)
        )
        pl_los_umi = np.where(d <= d_bp, pl1, pl2)
        pl_nlos_p = 35.3 * np.log10(d3) + 22.4 + 21.3 * np.log10(freq) - 0.3 * (h_ut - 1.5)
        pl_nlos_umi = np.maximum(pl_los_umi, pl_nlos_p)
        mask = umi[:, None]
        self.pl_los_db = np.where(mask, pl_los_umi, pl_los)
        self.pl_nlos_db = np.where(mask, pl_nlos_umi, pl_nlos)

    def evaluate(self, seed: int, fidelity: str) -> dict[str, np.ndarray]:
        """Return per-candidate radio and cash arrays. fidelity is 'analytical' or 'slot'."""
        cfg = self.cfg
        rng = np.random.default_rng(seed)
        demand_sigma = float(cfg["radio_knobs"].get("demand_seed_sigma_db", 1.0))
        demand_factor = float(10 ** (rng.normal(0.0, demand_sigma) / 10.0))
        sites = self.sites
        s_count = len(sites)
        b_count = len(self.blocks)
        if fidelity == "analytical":
            pl = self.p_los * self.pl_los_db + (1.0 - self.p_los) * self.pl_nlos_db
            gain = 10 ** (-pl / 10.0)
        elif fidelity == "slot":
            los = rng.random((s_count, b_count)) < self.p_los
            sigma = np.array([s.sigma_shadow_db for s in sites])[:, None]
            knobs = cfg["radio_knobs"]
            if knobs.get("pl_model") == "umi":
                sigma = np.where(
                    self.umi_site[:, None],
                    np.where(los, float(knobs.get("sigma_los_db", 4.0)), float(knobs.get("sigma_nlos_db", 7.82))),
                    sigma,
                )
            shadow = rng.normal(0.0, sigma, size=(s_count, b_count))
            block = np.where(los, 0.0, np.array([s.blockage_extra_db for s in sites])[:, None])
            if knobs.get("pl_model") == "umi":
                block = np.where(self.umi_site[:, None], 0.0, block)
            pl = np.where(los, self.pl_los_db, self.pl_nlos_db) + shadow + block
            gain = 10 ** (-pl / 10.0)
        else:
            raise ValueError(fidelity)

        days = int(cfg["horizon_days"])
        slots = int(cfg["slots_per_day"])
        dt = float(cfg["seconds_per_day"]) / slots
        on = self.grid["on"]
        p_frac = self.grid["p_frac"]
        spec = self.grid["spec"]
        n = self.n
        p_max = np.array([s.p_max_w for s in sites])
        bw = np.array([s.bw_hz for s in sites])
        kind_id = np.array([{"macro": 0, "small": 1, "subthz": 2}[s.kind] for s in sites])
        kind_index = [np.where(kind_id == k)[0] for k in range(3)]
        power = on * (p_frac[:, None] * p_max[None, :])
        hyst = float(cfg["radio_knobs"]["ho_hysteresis_lin"])
        packet_bits = float(cfg["caps"]["packet_bits"])
        lat_cap_s = float(cfg["caps"]["latency_ms"]) / 1000.0
        lat_oh = float(cfg["caps"]["latency_overhead_ms"]) / 1000.0
        rate_cap = float(cfg["caps"]["rate_urllc_mbps"]) * 1e6

        q_day = np.zeros((n, days))
        e_day = np.zeros((n, days))
        slot_fail = np.zeros(n)
        ho_count = np.zeros(n)
        ho_opp = 0
        prev_server = None
        pop = self.population
        pop_share = pop / pop.sum()
        demand0 = float(cfg["demand"]["bytes_per_sub_day_start"])
        demand1 = float(cfg["demand"]["bytes_per_sub_day_end"])

        p0 = np.array([s.p0_w for s in sites])
        delta = np.array([s.delta_p for s in sites])
        pin_w = np.where(on, p0[None, :] + delta[None, :] * power, 0.0)

        for d in range(days):
            if fidelity == "slot":
                fade_day = rng.exponential(1.0, size=(slots, s_count, b_count))
            else:
                fade_day = np.ones((slots, s_count, b_count))
            dem_scale = demand0 + (demand1 - demand0) * (d / max(days - 1, 1))
            for ell in range(slots):
                g = gain * fade_day[ell]
                rx = power[:, :, None] * g[None, :, :]
                if prev_server is None:
                    server = np.argmax(rx, axis=1)
                else:
                    current = rx[np.arange(n)[:, None], prev_server, np.arange(b_count)[None, :]]
                    best = np.argmax(rx, axis=1)
                    best_rx = rx[np.arange(n)[:, None], best, np.arange(b_count)[None, :]]
                    switch = best_rx > current * hyst
                    server = np.where(switch, best, prev_server)
                    ho_count += switch.sum(axis=1)
                    ho_opp += b_count
                sig = rx[np.arange(n)[:, None], server, np.arange(b_count)[None, :]]
                server_kind = kind_id[server]
                inter = np.zeros((n, b_count))
                for kind in range(3):
                    idx = kind_index[kind]
                    if len(idx) == 0:
                        continue
                    band = rx[:, idx, :].sum(axis=1)
                    use = server_kind == kind
                    inter = np.where(use, band - sig, inter)
                bw_s = bw[server]
                su = spec[:, 0][:, None]
                noise = NOISE_W_PER_HZ * np.maximum(bw_s * su, 1.0)
                sinr_u = sig / (noise + inter + 1e-30)
                se_cap = float(cfg["radio_knobs"]["se_cap_bps_hz"])
                se_u = np.minimum(np.log2(1.0 + sinr_u), se_cap)
                se_e = np.minimum(
                    np.log2(1.0 + sig / (NOISE_W_PER_HZ * np.maximum(bw_s * spec[:, 1][:, None], 1.0) + inter + 1e-30)),
                    se_cap,
                )
                rate_u = (bw_s * su) * se_u
                rate = rate_u + (bw_s * spec[:, 1][:, None]) * se_e
                attached = np.zeros((n, s_count))
                for b in range(b_count):
                    attached[np.arange(n), server[:, b]] += 1.0
                share = 1.0 / np.maximum(attached[np.arange(n)[:, None], server], 1.0)
                rate_u = rate_u * share
                rate = rate * share
                # Subscriber stock is applied after the day; use a demand proxy linear in population.
                # True M_t scaling is applied in the cash loop via a second pass on q ratios.
                bits_cap = rate * dt
                slot_fail += ((rate_u < rate_cap) | ((packet_bits / np.maximum(rate_u, 1.0) + lat_oh) > lat_cap_s)).mean(axis=1)
                if ell == 0 and d == 0:
                    cap_bits = np.zeros((n, days, b_count))
                cap_bits[:, d, :] += bits_cap
                prev_server = server
            e_day[:, d] = pin_w.sum(axis=1) * dt * slots

        slot_fail /= days * slots
        ho_rate = ho_count / max(ho_opp, 1)

        # Cash and subscribers. Demand bits scale with M_t, so q is recomputed from stored capacity.
        m0 = float(cfg["initial"]["subscribers"])
        k0 = float(cfg["initial"]["cash"])
        rho = float(cfg["prices"]["rho"])
        eta = float(cfg["prices"]["eta_per_j"])
        rent = float(cfg["prices"]["rent_per_site_day"])
        bh = float(cfg["prices"]["backhaul_per_site_day"])
        maint = float(cfg["prices"]["maint_frac_of_fixed_opex"])
        scale = float(cfg["churn"]["delta_m_scale"])
        steep = float(cfg["churn"]["logistic_steepness"])
        n_plus = float(cfg["churn"]["new_market_per_day"])
        n_minus = float(cfg["churn"]["exit_per_day"])
        q0 = float(cfg["rival"]["q_riv_start"])
        q1 = float(cfg["rival"]["q_riv_end"])
        fixed = np.array([s.fixed_opex for s in sites])
        build = np.array([s.build_cost for s in sites])
        new = on.copy()
        for i, s in enumerate(sites):
            if s.site_id in cfg["initial"]["installed"]:
                new[:, i] = False
        i_plus = (new * build[None, :]).sum(axis=1)
        n_on = on.sum(axis=1)
        opex_fixed = (on * fixed[None, :]).sum(axis=1) * (1.0 + maint) + n_on * (rent + bh)

        q = np.zeros((n, days))
        cash = np.zeros((n, days + 1))
        subs = np.zeros((n, days + 1))
        churn = np.zeros((n, days))
        cash[:, 0] = k0
        subs[:, 0] = m0
        total_pop = float(self.population.sum())
        for d in range(days):
            dem_scale = demand0 + (demand1 - demand0) * (d / max(days - 1, 1))
            # bits demanded this day at M=1, then times M
            bits_per_sub = dem_scale * 8.0 * demand_factor
            block_bits = subs[:, d][:, None] * (self.population / total_pop)[None, :] * bits_per_sub
            served = np.minimum(cap_bits[:, d, :], block_bits)
            dem = block_bits.sum(axis=1)
            q[:, d] = np.where(dem > 0, served.sum(axis=1) / dem, 1.0)
            q_riv = q0 + (q1 - q0) * (d / max(days - 1, 1))
            energy_cost = eta * e_day[:, d]
            opex = opex_fixed + energy_cost
            invest = i_plus if d == 0 else 0.0
            revenue = rho * subs[:, d] * q[:, d]
            cash[:, d + 1] = cash[:, d] + revenue - opex - invest
            flow = scale * np.tanh(steep * (q[:, d] - q_riv))
            churn[:, d] = flow
            subs[:, d + 1] = np.maximum(0.0, subs[:, d] + flow + n_plus - n_minus)
            q_day[:, d] = q[:, d]

        q_mean = q.mean(axis=1)
        e_tot = e_day.sum(axis=1)
        min_cash = cash[:, 1:].min(axis=1)
        cash_ok = (i_plus <= k0) & (min_cash >= 0.0)
        q_min = float(cfg["caps"]["q_min"])
        tech_ok = (
            (q_mean >= q_min)
            & (e_tot <= float(cfg["caps"]["e_max_j"]))
            & (ho_rate <= float(cfg["caps"]["r_ho_max"]))
        )
        # A+: static reserve. Build plus fixed OPEX over the horizon, no energy, revenue, or churn.
        penalty = i_plus + float(days) * opex_fixed
        penalty_ok = penalty <= k0
        # Cheap radio scores. Coverage at a fixed received-power threshold, and a noise-limited
        # served-demand fraction (no co-channel interference, no fast fade) at the opening subscriber stock.
        q_cov, q_snr = self._cheap_radio(power, gain, spec, bw, demand_factor)
        cov_ok = q_cov >= q_min
        snr_ok = q_snr >= q_min
        cash_s = np.zeros((n, days + 1))
        subs_s = np.zeros((n, days + 1))
        cash_s[:, 0] = k0
        subs_s[:, 0] = m0
        for d in range(days):
            q_riv = q0 + (q1 - q0) * (d / max(days - 1, 1))
            invest = i_plus if d == 0 else 0.0
            opex = opex_fixed + eta * e_day[:, d]
            revenue = rho * subs_s[:, d] * q_snr
            cash_s[:, d + 1] = cash_s[:, d] + revenue - opex - invest
            flow = scale * np.tanh(steep * (q_snr - q_riv))
            subs_s[:, d + 1] = np.maximum(0.0, subs_s[:, d] + flow + n_plus - n_minus)
        cash_ok_snr = (i_plus <= k0) & (cash_s[:, 1:].min(axis=1) >= 0.0)
        # Radio-blind cash for condition B: revenue uses q_tilde, energy uses a nominal load.
        q_tilde = float(cfg["radio_knobs"]["q_tilde"])
        nom = float(cfg["radio_knobs"]["energy_nominal_frac"])
        e_nom = (np.where(on, p0[None, :] + delta[None, :] * (p_max[None, :] * nom), 0.0).sum(axis=1) * float(cfg["seconds_per_day"]))
        cash_b = np.zeros((n, days + 1))
        subs_b = np.zeros((n, days + 1))
        cash_b[:, 0] = k0
        subs_b[:, 0] = m0
        for d in range(days):
            q_riv = q0 + (q1 - q0) * (d / max(days - 1, 1))
            invest = i_plus if d == 0 else 0.0
            opex = opex_fixed + eta * e_nom
            revenue = rho * subs_b[:, d] * q_tilde
            cash_b[:, d + 1] = cash_b[:, d] + revenue - opex - invest
            flow = scale * np.tanh(steep * (q_tilde - q_riv))
            subs_b[:, d + 1] = np.maximum(0.0, subs_b[:, d] + flow + n_plus - n_minus)
        cash_ok_blind = (i_plus <= k0) & (cash_b[:, 1:].min(axis=1) >= 0.0)

        return {
            "q_mean": q_mean,
            "e_tot": e_tot,
            "k_h": cash[:, -1],
            "k_min": min_cash,
            "m_h": subs[:, -1],
            "churn_sum": churn.sum(axis=1),
            "slot_fail": slot_fail,
            "tech_ok": tech_ok,
            "cash_ok": cash_ok,
            "cash_ok_blind": cash_ok_blind,
            "opex_fixed_day": opex_fixed,
            "i_plus": i_plus,
            "penalty": penalty,
            "penalty_ok": penalty_ok,
            "q_cov": q_cov,
            "q_snr": q_snr,
            "cov_ok": cov_ok,
            "snr_ok": snr_ok,
            "cash_ok_snr": cash_ok_snr,
        }

    def _cheap_radio(
        self,
        power: np.ndarray,
        gain: np.ndarray,
        spec: np.ndarray,
        bw: np.ndarray,
        demand_factor: float,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Coverage fraction and noise-limited served demand. No interference and no fast fade."""
        cfg = self.cfg
        thr_dbm = float(cfg["radio_knobs"].get("rsrp_thr_dbm", -90.0))
        thr_w = 10 ** ((thr_dbm - 30.0) / 10.0)
        rx = power[:, :, None] * gain[None, :, :]
        rsrp = rx.max(axis=1)
        q_cov = (rsrp >= thr_w).mean(axis=1)

        n, s_count = power.shape
        b_count = gain.shape[1]
        server = np.argmax(rx, axis=1)
        sig = rx[np.arange(n)[:, None], server, np.arange(b_count)[None, :]]
        bw_s = bw[server]
        su = spec[:, 0][:, None]
        se_cap = float(cfg["radio_knobs"]["se_cap_bps_hz"])
        noise_u = NOISE_W_PER_HZ * np.maximum(bw_s * su, 1.0)
        noise_e = NOISE_W_PER_HZ * np.maximum(bw_s * spec[:, 1][:, None], 1.0)
        se_u = np.minimum(np.log2(1.0 + sig / noise_u), se_cap)
        se_e = np.minimum(np.log2(1.0 + sig / noise_e), se_cap)
        rate = (bw_s * su) * se_u + (bw_s * spec[:, 1][:, None]) * se_e
        attached = np.zeros((n, s_count))
        np.add.at(attached, (np.arange(n)[:, None], server), 1.0)
        share = 1.0 / np.maximum(attached[np.arange(n)[:, None], server], 1.0)
        rate = rate * share

        days = int(cfg["horizon_days"])
        demand0 = float(cfg["demand"]["bytes_per_sub_day_start"])
        demand1 = float(cfg["demand"]["bytes_per_sub_day_end"])
        span = np.arange(days) / max(days - 1, 1)
        bits_per_sub = float(np.mean(demand0 + (demand1 - demand0) * span) * 8.0 * demand_factor)
        pop_share = self.population / self.population.sum()
        block_bits = float(cfg["initial"]["subscribers"]) * pop_share * bits_per_sub
        cap_bits = rate * float(cfg["seconds_per_day"])
        served = np.minimum(cap_bits, block_bits[None, :])
        dem = float(block_bits.sum())
        q_snr = served.sum(axis=1) / dem if dem > 0 else np.ones(n)
        return q_cov, q_snr
