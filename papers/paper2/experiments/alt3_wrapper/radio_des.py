"""Discrete-event / slot-level radio map for Alternative 3.

Richer than a pure closed-form stand-in:
  - TR 38.901-style path loss (UMa / UMi) with shadowing
  - time-varying load-coupled interference across slots
  - optional geometric + probabilistic blockage at mmWave / sub-THz
  - per-slot max-min resource allocation with spectrum splits
  - EARTH site-energy model

Ideas reused from ``web/sim/twin/ran/`` (channel, cells, network) without
pulling SUMO, ns-3, or the full twin engine. Demand positions are synthetic
UE samples on the freeze geometry, not SUMO trajectories.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

# EARTH-style static / load coefficients (order-of-magnitude from twin cells.py)
EARTH = {
    "macro": {"p0_w": 130.0, "dp": 4.7, "psleep_w": 75.0},
    "small": {"p0_w": 56.0, "dp": 2.6, "psleep_w": 39.0},
    "subthz": {"p0_w": 38.0, "dp": 2.0, "psleep_w": 22.0},
}

HEIGHT = {"macro": 28.0, "small": 8.0, "subthz": 6.0}
SCENARIO = {"macro": 0, "small": 1, "subthz": 1}  # 0 UMa, 1 UMi
UE_GAIN_DB = {"macro": 0.0, "small": 8.0, "subthz": 12.0}
TX_GAIN_DBI = {"macro": 17.0, "small": 26.0, "subthz": 32.0}
INTERF_SUPP_DB = {"macro": 0.0, "small": -10.0, "subthz": -15.0}
MAX_SE = {"macro": 7.4, "small": 6.2, "subthz": 5.5}
AIR_LAT_MS = {"macro": 2.5, "small": 1.0, "subthz": 0.25}
MIN_SINR_DB = {"macro": -7.0, "small": -3.0, "subthz": 0.0}
BAND_PRIORITY = {"macro": 0, "small": 1, "subthz": 2}
SUBTHZ_NLOS_EXTRA_DB = 10.0
NOISE_FIGURE_DB = 7.0
UE_H = 1.5
N_UE_SAMPLE = 48  # synthetic UEs per slot (not full population)
# Daily bytes → mean Mbps understates slot peaks; freeze demand is a daily
# mean, so slot offered load uses this peak-to-average factor (NOTES.md).
PEAK_TO_AVG = 3.5


@dataclass
class Site:
    sid: str
    kind: str
    x: float
    y: float
    freq_ghz: float
    bw_mhz: float
    p_max_w: float
    build_cost: float
    fixed_opex: float


@dataclass
class DayRadioOut:
    q_t: float
    energy_j: dict[str, float]
    energy_total_j: float
    r_ho: float
    mean_latency_ms: float
    served_urllc_ok: float


def build_geometry(cfg: dict[str, Any]) -> tuple[np.ndarray, list[Site], set[str]]:
    """Return block centres, candidate sites, and initially installed IDs."""
    g = cfg["geometry"]
    n = int(g["n_blocks"])
    spacing = float(g["block_spacing_m"])
    side = int(np.ceil(np.sqrt(n)))
    blocks = []
    for i in range(n):
        r, c = divmod(i, side)
        blocks.append(((c + 0.5) * spacing, (r + 0.5) * spacing))
    blocks_xy = np.asarray(blocks, dtype=float)

    cands = cfg["candidates"]
    sites: list[Site] = []
    # Place macros near centre; small / sub-THz on a ring of blocks.
    cx = float(blocks_xy[:, 0].mean())
    cy = float(blocks_xy[:, 1].mean())
    order = np.argsort(np.hypot(blocks_xy[:, 0] - cx, blocks_xy[:, 1] - cy))

    def add_kind(kind: str, count: int) -> None:
        meta = cands[kind]
        for i in range(count):
            bi = int(order[i % len(order)])
            # jitter off the exact block centre so co-sited kinds differ
            jx = (i % 3 - 1) * 12.0
            jy = ((i // 3) % 3 - 1) * 12.0
            sites.append(
                Site(
                    sid=f"{kind}_{i}",
                    kind=kind,
                    x=float(blocks_xy[bi, 0] + jx),
                    y=float(blocks_xy[bi, 1] + jy),
                    freq_ghz=float(meta["freq_ghz"]),
                    bw_mhz=float(meta["bw_mhz"]),
                    p_max_w=float(meta["p_max_w"]),
                    build_cost=float(meta["build_cost"]),
                    fixed_opex=float(meta["fixed_opex"]),
                )
            )

    add_kind("macro", int(cands["macro"]["n"]))
    add_kind("small", int(cands["small"]["n"]))
    add_kind("subthz", int(cands["subthz"]["n"]))
    installed = set(cfg["initial"]["installed"])
    return blocks_xy, sites, installed


def _pathloss_db(d2d: np.ndarray, fc: np.ndarray, h_bs: np.ndarray, los: np.ndarray, scen: np.ndarray) -> np.ndarray:
    d3d = np.sqrt(d2d ** 2 + (h_bs - UE_H) ** 2)
    d3d = np.maximum(d3d, 10.0)
    lf = np.log10(fc)
    ld = np.log10(d3d)
    uma_los = 28.0 + 22.0 * ld + 20.0 * lf
    uma_nlos = np.maximum(uma_los, 13.54 + 39.08 * ld + 20.0 * lf - 0.6 * (UE_H - 1.5))
    umi_los = 32.4 + 21.0 * ld + 20.0 * lf
    umi_nlos = np.maximum(umi_los, 22.4 + 35.3 * ld + 21.3 * lf - 0.3 * (UE_H - 1.5))
    pl_los = np.where(scen == 0, uma_los, umi_los)
    pl_nlos = np.where(scen == 0, uma_nlos, umi_nlos)
    return np.where(los, pl_los, pl_nlos)


def _atmospheric_db(d2d: np.ndarray, fc: np.ndarray) -> np.ndarray:
    alpha = np.where(fc > 100.0, 1.5, np.where(fc > 20.0, 0.12, 0.0))
    return alpha * d2d / 1000.0


def _spectral_efficiency(sinr_db: np.ndarray, max_se: float) -> np.ndarray:
    sinr = 10 ** (np.clip(sinr_db, -20, 50) / 10)
    se = 0.75 * np.log2(1.0 + sinr)
    se = np.minimum(se, max_se)
    return np.where(sinr_db < -9.5, 0.0, se)


def _building_boxes(blocks_xy: np.ndarray, spacing: float) -> np.ndarray:
    """Sparse building footprints used only for optional mmWave blockage rays."""
    boxes = []
    half = 0.18 * spacing
    for i, (x, y) in enumerate(blocks_xy):
        if i % 2 == 0:  # every other block hosts a taller slab
            boxes.append([x - half, y - half, x + half, y + half, 15.0])
    return np.asarray(boxes, dtype=np.float32) if boxes else np.zeros((0, 5), dtype=np.float32)


def _los_probability(d2d: np.ndarray, scen: np.ndarray) -> np.ndarray:
    """TR 38.901 Table 7.4.2-1 LOS probability (UMa / UMi-Street Canyon)."""
    d = np.maximum(d2d, 1.0)
    # UMa
    p_uma = np.where(d <= 18.0, 1.0, (18.0 / d) + np.exp(-d / 63.0) * (1.0 - 18.0 / d))
    # UMi
    p_umi = np.where(d <= 18.0, 1.0, (18.0 / d) + np.exp(-d / 36.0) * (1.0 - 18.0 / d))
    return np.where(scen == 0, p_uma, p_umi)


def _los_mask(
    ue_xy: np.ndarray,
    cell_xy: np.ndarray,
    cell_h: np.ndarray,
    boxes: np.ndarray,
    fc: np.ndarray,
    scen: np.ndarray,
    rng: np.random.Generator,
    blockage: bool,
) -> np.ndarray:
    """Statistical TR 38.901 LOS, plus optional geometric blockage at mmWave/sub-THz."""
    n, m = len(ue_xy), len(cell_xy)
    if n == 0 or m == 0:
        return np.ones((n, m), dtype=bool)
    d2d = np.hypot(ue_xy[:, 0:1] - cell_xy[None, :, 0], ue_xy[:, 1:2] - cell_xy[None, :, 1])
    p_los = _los_probability(d2d, scen[None, :])
    los = rng.random((n, m)) < p_los
    if not blockage or len(boxes) == 0:
        return los
    # Optional extra blockage only on carriers > 20 GHz (task: mmWave / sub-THz).
    high = fc > 20.0
    if not np.any(high):
        return los
    boxes_u = boxes[boxes[:, 4] > UE_H]
    if len(boxes_u) == 0:
        return los
    bx0, by0, bx1, by1, bh = (boxes_u[:, i][None, None, :] for i in range(5))
    blocked = np.zeros((n, m), dtype=bool)
    chunk = 24
    for s in range(0, n, chunk):
        u = ue_xy[s : s + chunk]
        ox = u[:, 0][:, None, None]
        oy = u[:, 1][:, None, None]
        dx = (cell_xy[:, 0][None, :] - u[:, 0][:, None])[:, :, None]
        dy = (cell_xy[:, 1][None, :] - u[:, 1][:, None])[:, :, None]
        ix = 1.0 / np.where(np.abs(dx) < 1e-6, 1e-6, dx)
        iy = 1.0 / np.where(np.abs(dy) < 1e-6, 1e-6, dy)
        tx0, tx1 = (bx0 - ox) * ix, (bx1 - ox) * ix
        ty0, ty1 = (by0 - oy) * iy, (by1 - oy) * iy
        t_enter = np.maximum(np.minimum(tx0, tx1), np.minimum(ty0, ty1))
        t_exit = np.minimum(np.maximum(tx0, tx1), np.maximum(ty0, ty1))
        hit = (t_enter < t_exit) & (t_exit > 0) & (t_enter < 1)
        t_clip = np.clip(t_enter, 0, 1)
        ray_h = UE_H + (cell_h[None, :, None] - UE_H) * t_clip
        blocked[s : s + chunk] = np.any(hit & (bh > ray_h), axis=2)
    los = np.where(high[None, :], los & ~blocked, los)
    return los


def _max_min_fair(demand: np.ndarray, need_per_unit: np.ndarray, budget: float = 1.0) -> tuple[np.ndarray, float]:
    k = len(demand)
    if k == 0:
        return np.zeros(0), 0.0
    need = demand * need_per_unit
    order = np.argsort(need)
    alloc = np.zeros(k)
    remaining = budget
    for i, idx in enumerate(order):
        share = remaining / (k - i)
        give = min(need[idx], share)
        alloc[idx] = give
        remaining -= give
    thr = np.where(need_per_unit > 0, alloc / np.maximum(need_per_unit, 1e-12), 0.0)
    return np.minimum(thr, demand), budget - remaining


@dataclass
class RadioDES:
    cfg: dict[str, Any]
    blocks_xy: np.ndarray
    sites: list[Site]
    site_by_id: dict[str, Site] = field(init=False)
    boxes: np.ndarray = field(init=False)

    def __post_init__(self) -> None:
        self.site_by_id = {s.sid: s for s in self.sites}
        spacing = float(self.cfg["geometry"]["block_spacing_m"])
        self.boxes = _building_boxes(self.blocks_xy, spacing)

    def sample_ues(self, rng: np.random.Generator, n: int | None = None) -> tuple[np.ndarray, np.ndarray]:
        """Synthetic UE positions + slice index (0 eMBB, 1 URLLC)."""
        n = N_UE_SAMPLE if n is None else n
        bi = rng.integers(0, len(self.blocks_xy), size=n)
        spacing = float(self.cfg["geometry"]["block_spacing_m"])
        jitter = (rng.random((n, 2)) - 0.5) * 0.7 * spacing
        xy = self.blocks_xy[bi] + jitter
        # ~20% URLLC
        slice_idx = (rng.random(n) < 0.20).astype(int)
        return xy, slice_idx

    def simulate_day(
        self,
        installed: set[str],
        power_frac: float,
        spectrum_split: tuple[float, float],
        bytes_per_sub: float,
        subscribers: float,
        rng: np.random.Generator,
        blockage: bool = True,
    ) -> DayRadioOut:
        active = [self.site_by_id[s] for s in sorted(installed) if s in self.site_by_id]
        if not active:
            return DayRadioOut(0.0, {}, 0.0, 1.0, 1e3, 0.0)

        slots = int(self.cfg["slots_per_day"])
        caps = self.cfg["caps"]
        rate_urllc = float(caps["rate_urllc_mbps"])
        lat_cap = float(caps["latency_ms"])
        # eMBB rate target from daily bytes → average Mbps per UE sample weight
        pop = float(self.cfg["geometry"]["population_per_block"]) * len(self.blocks_xy)
        # Mean Mbps from daily bytes, then peak-hour slot load.
        mbps_per_sub = bytes_per_sub * 8.0 / 86400.0 / 1e6
        total_demand_mbps = max(subscribers, 1.0) * mbps_per_sub * PEAK_TO_AVG

        kinds = [s.kind for s in active]
        m = len(active)
        cxy = np.array([[s.x, s.y] for s in active], dtype=float)
        ch = np.array([HEIGHT[k] for k in kinds], dtype=float)
        fc = np.array([s.freq_ghz for s in active], dtype=float)
        scen = np.array([SCENARIO[k] for k in kinds], dtype=float)
        bw_hz = np.array([s.bw_mhz * 1e6 for s in active], dtype=float)
        p_tx_w = np.array([s.p_max_w * power_frac for s in active], dtype=float)
        eirp_dbm = 10 * np.log10(np.maximum(p_tx_w, 1e-12) * 1000.0) + np.array([TX_GAIN_DBI[k] for k in kinds])
        ue_gain = np.array([UE_GAIN_DB[k] for k in kinds])
        supp = 10 ** (np.array([INTERF_SUPP_DB[k] for k in kinds]) / 10.0)
        same = np.array([[a == b for b in kinds] for a in kinds], dtype=float)
        np.fill_diagonal(same, 0.0)

        energy_j = {s.sid: 0.0 for s in active}
        slot_seconds = 86400.0 / slots
        ok_bytes = 0.0
        dem_bytes = 0.0
        ho_events = 0
        ho_denom = 0
        lat_acc = 0.0
        lat_n = 0
        urllc_ok = 0.0
        urllc_n = 0.0
        prev_serving: np.ndarray | None = None
        # load state carries across slots → time-varying interference
        load = np.full(m, 0.35)

        # Fix UE geometry + LOS + large-scale SF for the day; slots vary
        # interference load and a small SF innovation (keeps HO meaningful but bounded).
        xy, slice_idx = self.sample_ues(rng)
        n = len(xy)
        ue_w = np.where(slice_idx == 1, 0.15, 1.0)
        ue_w = ue_w / ue_w.sum() * total_demand_mbps
        demand_base = ue_w.copy()
        demand_base = np.where(slice_idx == 1, np.maximum(demand_base, rate_urllc), demand_base)

        d2d = np.hypot(xy[:, 0:1] - cxy[None, :, 0], xy[:, 1:2] - cxy[None, :, 1])
        los = _los_mask(xy, cxy, ch, self.boxes, fc, scen, rng, blockage=blockage)
        pl0 = _pathloss_db(d2d, fc[None, :], ch[None, :], los, scen[None, :])
        pl0 = pl0 + _atmospheric_db(d2d, fc[None, :])
        is_thz = np.array([k == "subthz" for k in kinds])
        pl0 = pl0 + np.where((~los) & is_thz[None, :], SUBTHZ_NLOS_EXTRA_DB, 0.0)
        sf_std = np.where(los, 4.0, np.where(scen[None, :] == 0, 6.0, 7.82))
        sf_day = rng.standard_normal((n, m)) * sf_std
        leave_db = 6.0

        for slot in range(slots):
            # mild per-slot demand flicker (time-varying load)
            demand = demand_base * (0.90 + 0.20 * rng.random(n))
            sf = sf_day + 0.35 * rng.standard_normal((n, m)) * sf_std
            rx_dbm = eirp_dbm[None, :] + ue_gain[None, :] - pl0 - sf
            noise_mw = 10 ** ((-174.0 + 10 * np.log10(bw_hz) + NOISE_FIGURE_DB) / 10.0)
            rx_mw = 10 ** (rx_dbm / 10.0)
            interf = (rx_mw * load[None, :]) @ same * supp[None, :]
            # slot-varying residual interference (out-of-tier / noise floor flicker)
            interf = interf + noise_mw[None, :] * (0.05 * rng.random((n, m)))
            sinr_db = 10 * np.log10(rx_mw / (interf + noise_mw[None, :]))

            min_sinr = np.array([MIN_SINR_DB[k] for k in kinds])
            prio = np.array([BAND_PRIORITY[k] for k in kinds], dtype=float)
            # association: prefer higher band when usable (twin-style), then SINR
            usable = sinr_db >= min_sinr[None, :]
            score = np.where(usable, prio[None, :] * 100.0 + sinr_db, -np.inf)
            serving = np.argmax(score, axis=1)
            has = np.isfinite(score[np.arange(n), serving])
            serving = np.where(has, serving, -1)
            if prev_serving is not None:
                # A3-style leave margin
                for ui in range(n):
                    old = int(prev_serving[ui])
                    new = int(serving[ui])
                    if old >= 0 and old < m and new >= 0 and old != new:
                        if usable[ui, old] and (sinr_db[ui, new] + prio[new] * 100.0) < (
                            sinr_db[ui, old] + prio[old] * 100.0 + leave_db
                        ):
                            serving[ui] = old
            sinr_s = np.where(serving >= 0, sinr_db[np.arange(n), np.clip(serving, 0, m - 1)], -30.0)

            if prev_serving is not None:
                both = (serving >= 0) & (prev_serving >= 0)
                ho_events += int(np.sum(both & (serving != prev_serving)))
                ho_denom += int(np.sum(both))
            prev_serving = serving.copy()

            # per-cell, per-slice scheduling with spectrum_split on (eMBB, URLLC)
            thr = np.zeros(n)
            lat = np.full(n, 50.0)
            emb_share, url_share = spectrum_split
            new_load = np.zeros(m)
            for ci, site in enumerate(active):
                mask = serving == ci
                if not mask.any():
                    new_load[ci] = 0.05
                    continue
                se_all = _spectral_efficiency(sinr_s, MAX_SE[site.kind])
                used_total = 0.0
                for si, share in ((0, emb_share), (1, url_share)):
                    smask = mask & (slice_idx == si)
                    if not smask.any() or share <= 0:
                        continue
                    se = se_all[smask]
                    cap = site.bw_mhz * share * np.maximum(se, 1e-6)
                    need = np.where(se > 0, 1.0 / cap, 1e9)
                    t, used = _max_min_fair(demand[smask], need)
                    thr[smask] = np.where(se > 0, t, 0.0)
                    used_total += used * share
                    rho = min(used, 0.97)
                    air = AIR_LAT_MS[site.kind]
                    starving = t < 0.95 * demand[smask]
                    lat[smask] = air * (1.0 + rho / (1.0 - rho)) + np.where(starving, 15.0, 0.0)
                new_load[ci] = float(min(max(used_total, 0.05), 1.0))
            # EMA load → time-varying interference into next slot
            load = 0.6 * load + 0.4 * new_load

            # QoS accounting (bytes ~ demand * ok)
            rate_ok = thr >= 0.95 * demand
            lat_ok = lat <= lat_cap
            ok = rate_ok & lat_ok & (serving >= 0)
            ok_bytes += float(demand[ok].sum())
            dem_bytes += float(demand.sum())
            lat_acc += float(lat[serving >= 0].sum()) if np.any(serving >= 0) else 0.0
            lat_n += int(np.sum(serving >= 0))
            u_mask = slice_idx == 1
            urllc_n += float(u_mask.sum())
            urllc_ok += float(np.sum(ok & u_mask))

            # EARTH energy for this slot
            for ci, site in enumerate(active):
                eparams = EARTH[site.kind]
                p_w = eparams["p0_w"] + eparams["dp"] * site.p_max_w * power_frac * max(load[ci], 0.05)
                energy_j[site.sid] += p_w * slot_seconds

        q_t = ok_bytes / max(dem_bytes, 1e-9)
        r_ho = ho_events / max(ho_denom, 1)
        mean_lat = lat_acc / max(lat_n, 1)
        u_frac = urllc_ok / max(urllc_n, 1.0)
        return DayRadioOut(
            q_t=float(np.clip(q_t, 0.0, 1.0)),
            energy_j=energy_j,
            energy_total_j=float(sum(energy_j.values())),
            r_ho=float(r_ho),
            mean_latency_ms=float(mean_lat),
            served_urllc_ok=float(u_frac),
        )


def tech_feasible(out: DayRadioOut, cfg: dict[str, Any]) -> bool:
    caps = cfg["caps"]
    return (
        out.q_t >= float(caps["q_min"])
        and out.energy_total_j <= float(caps["e_max_j"])
        and out.r_ho <= float(caps["r_ho_max"])
    )


def tilde_q(installed: set[str], sites: list[Site]) -> float:
    """TEA-only quality score: deployment counts / bandwidth, no radio physics.

    Intentionally optimistic vs the DES radio so condition B can clear cash
    while later missing q_min under interference and blockage.
    """
    active = [s for s in sites if s.sid in installed]
    if not active:
        return 0.55
    n = len(active)
    bw = sum(s.bw_mhz for s in active)
    kinds = {s.kind for s in active}
    score = 0.80 + 0.025 * n + 0.00005 * bw + 0.02 * len(kinds)
    return float(np.clip(score, 0.0, 0.99))


def tilde_energy(installed: set[str], sites: list[Site], power_frac: float) -> dict[str, float]:
    """Nominal EARTH energy at assumed load 0.5 (no slot simulation)."""
    out = {}
    for s in sites:
        if s.sid not in installed:
            continue
        e = EARTH[s.kind]
        p_w = e["p0_w"] + e["dp"] * s.p_max_w * power_frac * 0.5
        out[s.sid] = p_w * 86400.0
    return out
