"""System-level RAN simulator: link budget, SINR, mobility management, scheduling."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .cells import SLICES, Cell
from .channel import ShadowField, atmospheric_loss_db, los_mask, pathloss_db, spectral_efficiency

UE_HEIGHT = 1.5
NOISE_FIGURE_DB = 7.0
UE_GAIN = {"macro": 0.0, "small": 8.0, "subthz": 12.0}
INTERFERENCE_SUPPRESSION_DB = {"macro": 0.0, "small": -10.0, "subthz": -15.0}
SUBTHZ_NLOS_BLOCKAGE_DB = 10.0
LEAVE_MARGIN_DB = 4.0  # A2-style hysteresis: stay on a band until SINR drops this far below its entry threshold
QOUT_SINR_DB = -10.0
URLLC_ADMIT_FRACTION = 0.25
# which RATs each device class supports (IoT modules are FR1-only, cars lack D-band)
KIND_SUPPORT = {
    "vehicle": {"macro", "small"},
    "pedestrian": {"macro", "small", "subthz"},
    "iot": {"macro"},
    "probe": {"macro", "small", "subthz"},
}


@dataclass
class LinkResult:
    serving: np.ndarray  # cell index per UE (-1 = no coverage)
    sinr_db: np.ndarray
    rsrp_dbm: np.ndarray
    score: np.ndarray  # N x M selection score (-inf when unusable)
    keep: np.ndarray  # N x M score for staying on a cell (lower leave threshold)
    los: np.ndarray


class RadioNetwork:
    def __init__(self, extent: float, boxes: np.ndarray):
        self.boxes = boxes
        self.shadow = ShadowField(extent)

    def link_budget(self, cells: list[Cell], xy: np.ndarray, kinds: np.ndarray,
                    load: np.ndarray | None = None) -> LinkResult:
        n, m = len(xy), len(cells)
        if m == 0 or n == 0:
            empty = np.zeros((n, m))
            return LinkResult(np.full(n, -1), np.full(n, -30.0), np.full(n, -150.0), empty - np.inf, empty - np.inf, empty.astype(bool))
        cxy = np.array([[c.x, c.y] for c in cells])
        ch = np.array([c.height for c in cells])
        fc = np.array([c.ctype.fc_ghz for c in cells])
        scen = np.array([c.ctype.scenario for c in cells])
        types = [c.ctype.key for c in cells]
        d2d = np.hypot(xy[:, 0:1] - cxy[None, :, 0], xy[:, 1:2] - cxy[None, :, 1])
        los = los_mask(xy, UE_HEIGHT, cxy, ch, self.boxes)
        pl = pathloss_db(d2d, fc[None, :], ch[None, :], UE_HEIGHT, los, scen[None, :])
        pl += atmospheric_loss_db(d2d, fc[None, :])
        is_thz = np.array([t == "subthz" for t in types])
        pl += np.where(~los & is_thz[None, :], SUBTHZ_NLOS_BLOCKAGE_DB, 0.0)
        sf_std = np.where(los, 4.0, np.where(scen[None, :] == 0, 6.0, 7.82))
        sf = self.shadow.sample([c.cid for c in cells], xy) * sf_std
        eirp = np.array([c.ctype.tx_dbm + c.ctype.gain_dbi + c.tx_boost_db for c in cells])
        ue_gain = np.array([UE_GAIN[t] for t in types])
        rx_dbm = eirp[None, :] + ue_gain[None, :] - pl - sf
        nprb = np.array([c.ctype.bw_mhz * 1e6 / (12 * 30e3 * (2 if c.ctype.fc_ghz > 20 else 1)) for c in cells])
        rsrp = rx_dbm - 10 * np.log10(12 * nprb)[None, :]

        bw = np.array([c.ctype.bw_mhz * 1e6 for c in cells])
        noise_mw = 10 ** ((-174 + 10 * np.log10(bw) + NOISE_FIGURE_DB) / 10)
        rx_mw = 10 ** (rx_dbm / 10)
        if load is None:
            load = np.ones(m)
        active = np.array([c.active for c in cells])
        same = np.array([[a.ctype.key == b.ctype.key for b in cells] for a in cells], dtype=float)
        np.fill_diagonal(same, 0.0)
        supp = 10 ** (np.array([INTERFERENCE_SUPPRESSION_DB[t] for t in types]) / 10)
        interf = (rx_mw * (load * active)[None, :]) @ same * supp[None, :]
        sinr_db = 10 * np.log10(rx_mw / (interf + noise_mw[None, :]))

        min_sinr = np.array([c.ctype.min_sinr_db for c in cells])
        prio = np.array([c.ctype.priority for c in cells])
        cio = np.array([c.cio_db for c in cells])
        support = np.zeros((n, m), dtype=bool)
        for kind, allowed in KIND_SUPPORT.items():
            rows = kinds == kind
            if rows.any():
                support[rows] = np.array([t in allowed for t in types])[None, :]
        margin = sinr_db + cio[None, :] - min_sinr[None, :]
        base = prio[None, :] * 1000.0 + rsrp + cio[None, :]
        ok = support & active[None, :]
        score = np.where(ok & (margin > 0), base, -np.inf)
        keep = np.where(ok & (margin > -LEAVE_MARGIN_DB), base, -np.inf)
        best = np.argmax(score, axis=1)
        has = np.isfinite(score[np.arange(n), best])
        serving = np.where(has, best, -1)
        return LinkResult(serving, sinr_db, rsrp, score, keep, los)


def max_min_fair(demand: np.ndarray, need_per_mbps: np.ndarray, budget: float = 1.0) -> tuple[np.ndarray, float]:
    """Max-min fair share of a resource budget.

    demand: Mbps requested; need_per_mbps: resource fraction consumed per Mbps.
    Returns (throughput per user, fraction of budget used).
    """
    k = len(demand)
    if k == 0:
        return np.zeros(0), 0.0
    need = demand * need_per_mbps
    order = np.argsort(need)
    alloc = np.zeros(k)
    remaining = budget
    for i, idx in enumerate(order):
        share = remaining / (k - i)
        give = min(need[idx], share)
        alloc[idx] = give
        remaining -= give
    thr = np.where(need_per_mbps > 0, alloc / np.maximum(need_per_mbps, 1e-12), 0.0)
    return np.minimum(thr, demand), budget - remaining


def schedule(cells: list[Cell], serving: np.ndarray, sinr_serving: np.ndarray, demand: np.ndarray,
             slice_idx: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per cell, per slice max-min fair scheduling with slice isolation.

    Returns (throughput Mbps per UE, latency ms per UE).
    """
    n = len(serving)
    thr = np.zeros(n)
    lat = np.full(n, np.nan)
    for ci, cell in enumerate(cells):
        mask = serving == ci
        cell.n_ues = int(mask.sum())
        cell.throughput_mbps = 0.0
        cell.demand_mbps = float(demand[mask].sum())
        used_total = 0.0
        lat_u = cell.ctype.air_latency_ms
        if not cell.active:
            cell.prb_util = 0.0
            cell.slice_util = {s: 0.0 for s in SLICES}
            cell.urllc_latency_ms = 0.0
            continue
        se_all = spectral_efficiency(sinr_serving, cell.ctype.max_se)
        for si, sname in enumerate(SLICES):
            smask = mask & (slice_idx == si)
            share = cell.slice_share[sname]
            if not smask.any() or share <= 0:
                cell.slice_util[sname] = 0.0
                continue
            se = se_all[smask]
            cap_per_frac = cell.ctype.bw_mhz * share * np.maximum(se, 1e-6)
            need = np.where(se > 0, 1.0 / cap_per_frac, 1e9)
            if sname == "URLLC":
                # GBR admission control: a flow needing over a quarter of the slice is not admitted to the
                # low-latency queue; it is served best-effort from what the admitted flows leave over.
                admitted = demand[smask] * need <= URLLC_ADMIT_FRACTION
                t = np.zeros(int(smask.sum()))
                t[admitted], used = max_min_fair(demand[smask][admitted], need[admitted])
                if (~admitted).any() and used < 1.0:
                    t[~admitted], _ = max_min_fair(demand[smask][~admitted], need[~admitted], 1.0 - used)
                used_all = used + float((t[~admitted] * need[~admitted]).sum())
            else:
                t, used = max_min_fair(demand[smask], need)
                used_all = used
            thr[smask] = np.where(se > 0, t, 0.0)
            cell.slice_util[sname] = float(used)
            used_total += used_all * share
        # work-conserving: PRBs a slice leaves idle are lent to eMBB (3GPP RRM policy "shared" resources)
        spare = 1.0 - used_total
        emask = mask & (slice_idx == 0) & (se_all > 0) & (thr < demand - 1e-6)
        if spare > 0.01 and emask.any():
            cap = cell.ctype.bw_mhz * se_all[emask]
            extra, used = max_min_fair(demand[emask] - thr[emask], 1.0 / cap, spare)
            thr[emask] += extra
            used_total += used
        for si, sname in enumerate(SLICES):
            smask = mask & (slice_idx == si)
            if not smask.any():
                continue
            rho = min(cell.slice_util[sname], 0.97)
            starving = thr[smask] < 0.95 * demand[smask]
            lat[smask] = lat_u * (1 + rho / (1 - rho)) + np.where(starving, 20.0, 0.0) + np.where(se_all[smask] > 0, 0.0, 50.0)
            if sname == "URLLC":
                cell.urllc_latency_ms = float(np.percentile(lat[smask], 90))
        if not (mask & (slice_idx == 1)).any():
            cell.urllc_latency_ms = 0.0
        cell.prb_util = float(min(used_total, 1.0))
        cell.throughput_mbps = float(thr[mask].sum())
        cell.history_util = (cell.history_util + [cell.prb_util])[-60:]
    return thr, lat
