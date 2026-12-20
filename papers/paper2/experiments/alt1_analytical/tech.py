"""Technical map F_tech: Shannon rates, EARTH energy, daily q_t and e_n,t."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

import numpy as np

from .channel import link_gain, noise_power_w, shannon_rate_bps
from .config import EARTH, PACKET_BITS_URLLC
from .geometry import Geometry, Site, site_by_id


@dataclass
class TechDayResult:
    q_t: float
    e_n: dict[str, float]  # Joules per site
    e_t: float
    r_ho: float
    rate_ok: bool
    energy_ok: bool
    ho_ok: bool
    tech_ok: bool
    mean_embb_mbps: float
    mean_urllc_mbps: float
    mean_latency_ms: float


def _active_sites(geom: Geometry, installed: Iterable[str]) -> list[Site]:
    by_id = site_by_id(geom)
    return [by_id[s] for s in installed if s in by_id]


def earth_pin_w(site: Site, p_tx_w: float, load: float = 1.0) -> float:
    """EARTH: P_in = P0 + Δp · P_tx · load."""
    meta = EARTH[site.ctype]
    return meta["p0_w"] + meta["dp"] * p_tx_w * max(load, 0.05)


def eval_tech_day(
    geom: Geometry,
    installed: list[str],
    power_frac: float,
    spectrum: tuple[float, float],
    cfg: dict[str, Any],
    day: int,
    rng: np.random.Generator,
    *,
    use_interference: bool = True,
) -> TechDayResult:
    """Evaluate one operating day (slots_per_day slots), vectorized.

    Busy-hour stand-in: a few UE probes per block; count scales with freeze
    population and bytes_per_sub_day growth. eMBB uses a peak SLA; URLLC uses
    freeze rate/latency caps. Tiers are orthogonal (same-ctype interference only).
    """
    caps = cfg["caps"]
    slots = int(cfg["slots_per_day"])
    sites = _active_sites(geom, installed)
    if not sites:
        return TechDayResult(
            q_t=0.0, e_n={}, e_t=0.0, r_ho=1.0,
            rate_ok=False, energy_ok=True, ho_ok=False, tech_ok=False,
            mean_embb_mbps=0.0, mean_urllc_mbps=0.0, mean_latency_ms=1e9,
        )

    block_xy = geom.block_xy
    n_b = len(block_xy)
    pop = geom.population
    n_s = len(sites)

    dem = cfg["demand"]
    h = max(int(cfg["horizon_days"]) - 1, 1)
    frac = day / h
    bytes_day = dem["bytes_per_sub_day_start"] + frac * (
        dem["bytes_per_sub_day_end"] - dem["bytes_per_sub_day_start"]
    )
    load_scale = bytes_day / float(dem["bytes_per_sub_day_start"])
    # ~4 UE probes/block at start (≈3.3% of 120), grows with demand.
    n_ue_block = np.maximum(1, np.round(0.033 * pop * load_scale).astype(int))
    embb_sla_bps = 6.0e6 * load_scale

    ue_block = np.repeat(np.arange(n_b), n_ue_block)
    n_ue = int(ue_block.size)
    ue_xy = block_xy[ue_block] + rng.normal(0.0, 8.0, size=(n_ue, 2))

    emb_share, url_share = float(spectrum[0]), float(spectrum[1])
    ho_hyst = 10 ** (3.0 / 10.0)

    # Day-constant path gains (U, S); slots add 1 dB jitter only.
    base_gains = np.stack(
        [
            link_gain(
                np.linalg.norm(ue_xy - np.array([s.x, s.y]), axis=1),
                s.ctype,
                s.freq_ghz,
                rng,
            )
            for s in sites
        ],
        axis=1,
    )
    p_tx_a = np.array([power_frac * s.p_max_w for s in sites], dtype=float)
    noise = np.array([noise_power_w(s.bw_mhz * 1e6) for s in sites])
    bw_hz = np.array([s.bw_mhz * 1e6 for s in sites])
    tier_bias = np.array([{"macro": 1.0, "small": 4.0, "subthz": 8.0}[s.ctype] for s in sites])
    ctype_id = np.array([{"macro": 0, "small": 1, "subthz": 2}[s.ctype] for s in sites])

    # Same-ctype interference mask (S, S): 1 where interferer shares the carrier.
    same_tier = (ctype_id[:, None] == ctype_id[None, :]).astype(float)
    np.fill_diagonal(same_tier, 0.0)

    slot_ok = np.zeros(slots)
    ho_changes = 0
    prev_assoc = None
    embb_rates: list[float] = []
    urllc_rates: list[float] = []
    latencies: list[float] = []
    site_load_acc = np.zeros(n_s)

    for ell in range(slots):
        jitter = 10 ** (rng.normal(0.0, 1.0, size=base_gains.shape) / 10.0)
        rx = base_gains * jitter * p_tx_a[None, :]
        score = rx * tier_bias[None, :]
        best = np.argmax(score, axis=1)
        if prev_assoc is None:
            assoc = best
        else:
            better = score[np.arange(n_ue), best] > score[np.arange(n_ue), prev_assoc] * ho_hyst
            assoc = np.where(better, best, prev_assoc)
            ho_changes += int(np.sum(assoc != prev_assoc))
        prev_assoc = assoc.copy()

        sig = rx[np.arange(n_ue), assoc]
        if use_interference:
            # (U,) interference = sum over same-tier other sites
            inter = (rx * same_tier[assoc]).sum(axis=1)
        else:
            inter = np.zeros(n_ue)
        sinr = sig / (inter + noise[assoc] + 1e-30)

        n_on = np.maximum(np.bincount(assoc, minlength=n_s), 1)
        bw_user = bw_hz[assoc] / n_on[assoc]
        rate_embb = shannon_rate_bps(sinr, bw_user * emb_share)
        rate_urllc = shannon_rate_bps(sinr, bw_user * url_share)
        lat_ms = np.where(rate_urllc > 0.0, (PACKET_BITS_URLLC / rate_urllc) * 1e3, np.inf)

        url_ok = (rate_urllc >= caps["rate_urllc_mbps"] * 1e6) & (lat_ms <= caps["latency_ms"])
        emb_ok = rate_embb >= embb_sla_bps
        slot_ok[ell] = float(np.mean(url_ok & emb_ok))
        embb_rates.append(float(np.mean(rate_embb) / 1e6))
        urllc_rates.append(float(np.mean(rate_urllc) / 1e6))
        finite = lat_ms[np.isfinite(lat_ms)]
        latencies.append(float(np.mean(finite)) if finite.size else 1e9)
        site_load_acc += n_on.astype(float) / max(n_ue, 1)

    load_frac = np.clip(site_load_acc / slots, 0.05, 1.0)

    q_t = float(np.mean(slot_ok))
    r_ho = ho_changes / max(n_ue * max(slots - 1, 1), 1)

    e_n: dict[str, float] = {}
    for j, s in enumerate(sites):
        pin = earth_pin_w(s, power_frac * s.p_max_w, load=float(load_frac[j]))
        e_n[s.sid] = pin * 86400.0
    e_t = float(sum(e_n.values()))

    rate_ok = q_t >= float(caps["q_min"])
    energy_ok = e_t <= float(caps["e_max_j"])
    ho_ok = r_ho <= float(caps["r_ho_max"])
    tech_ok = rate_ok and energy_ok and ho_ok

    return TechDayResult(
        q_t=q_t,
        e_n=e_n,
        e_t=e_t,
        r_ho=r_ho,
        rate_ok=rate_ok,
        energy_ok=energy_ok,
        ho_ok=ho_ok,
        tech_ok=tech_ok,
        mean_embb_mbps=float(np.mean(embb_rates)),
        mean_urllc_mbps=float(np.mean(urllc_rates)),
        mean_latency_ms=float(np.mean(latencies)),
    )


def eval_tech_horizon(
    geom: Geometry,
    installed_path: list[list[str]],
    power_frac: float,
    spectrum: tuple[float, float],
    cfg: dict[str, Any],
    rng: np.random.Generator,
    *,
    use_interference: bool = True,
) -> list[TechDayResult]:
    out = []
    for day, installed in enumerate(installed_path):
        out.append(
            eval_tech_day(
                geom, installed, power_frac, spectrum, cfg, day, rng,
                use_interference=use_interference,
            )
        )
    return out
