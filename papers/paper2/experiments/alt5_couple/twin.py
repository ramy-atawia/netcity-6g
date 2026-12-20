"""Low (analytical) and high (TR 38.901-style) technical maps for Alt5."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

import numpy as np

from .campaign import CampaignWorld, Site
from .economy import bytes_per_sub, step_economy

Fidelity = Literal["low", "high"]

K_BOLTZMANN = 1.380649e-23
T_K = 290.0
NOISE_FIG_DB = 7.0
SLOT_SECONDS = 86400.0 / 8.0  # default; overwritten from freeze slots_per_day


@dataclass
class DayTech:
    q: float
    energy_j_by_site: dict[str, float]
    e_total_j: float
    r_ho: float
    mean_rate_mbps: float
    urllc_ok_share: float
    tech_ok: bool


@dataclass
class DayResult:
    tech: DayTech
    eco: Any
    joint_ok: bool


def _noise_psd_w_hz() -> float:
    return K_BOLTZMANN * T_K * (10 ** (NOISE_FIG_DB / 10.0))


def closed_form_pl_db(dist_m: np.ndarray, freq_ghz: float) -> np.ndarray:
    """Analytical stand-in: closed-form log-distance PL (Alt1 family).

    Uses a higher path-loss exponent than free space so densification and
    band choice matter on the freeze geometry without a full map.
    """
    d = np.maximum(dist_m, 1.0)
    # 3.0 exponent + mild frequency-dependent clutter (urban stand-in).
    clutter = 6.0 + 4.0 * np.log10(max(freq_ghz, 1.0))
    return 32.4 + 20.0 * np.log10(freq_ghz) + 30.0 * np.log10(d) + clutter


def tr38901_pl_db(
    dist_m: np.ndarray,
    freq_ghz: float,
    h_bs: float,
    h_ut: float,
    los: np.ndarray,
    scenario: int,
) -> np.ndarray:
    """3GPP TR 38.901 Table 7.4.1-1 UMa/UMi path loss."""
    d2d = np.maximum(dist_m, 1.0)
    d3d = np.sqrt(d2d ** 2 + (h_bs - h_ut) ** 2)
    d3d = np.maximum(d3d, 10.0)
    lf = np.log10(freq_ghz)
    ld = np.log10(d3d)
    if scenario == 0:  # UMa
        los_pl = 28.0 + 22.0 * ld + 20.0 * lf
        nlos_pl = np.maximum(los_pl, 13.54 + 39.08 * ld + 20.0 * lf - 0.6 * (h_ut - 1.5))
    else:  # UMi street canyon
        los_pl = 32.4 + 21.0 * ld + 20.0 * lf
        nlos_pl = np.maximum(los_pl, 22.4 + 35.3 * ld + 21.3 * lf - 0.3 * (h_ut - 1.5))
    return np.where(los, los_pl, nlos_pl)


def los_probability(dist_m: np.ndarray, scenario: int) -> np.ndarray:
    """TR 38.901 LOS probability (outdoor UMa / UMi)."""
    d = np.maximum(dist_m, 1.0)
    if scenario == 0:  # UMa
        return np.minimum(18.0 / d, 1.0) * (1.0 - np.exp(-d / 63.0)) + np.exp(-d / 63.0)
    return np.minimum(18.0 / d, 1.0) * (1.0 - np.exp(-d / 36.0)) + np.exp(-d / 36.0)


def atmospheric_loss_db(dist_m: np.ndarray, freq_ghz: float) -> np.ndarray:
    alpha = 1.5 if freq_ghz > 100 else (0.12 if freq_ghz > 20 else 0.0)
    return alpha * dist_m / 1000.0


def shannon_se(sinr_db: np.ndarray, atten: float = 1.0, max_se: float = 7.4) -> np.ndarray:
    sinr = 10 ** (np.clip(sinr_db, -30, 50) / 10.0)
    se = atten * np.log2(1.0 + sinr)
    return np.minimum(se, max_se)


def _ue_positions(
    world: CampaignWorld,
    rng: np.random.Generator,
    fidelity: Fidelity,
) -> tuple[np.ndarray, np.ndarray]:
    """Active radio UE samples (capacity stress) and demand weights.

    Economy still uses the subscriber stock M_t. Radio q is scored on active
    terminals drawn from block population so per-cell sharing can miss caps.
    """
    # Low: few analytic probes per block. High: denser map samples.
    n_per = 2 if fidelity == "low" else 5
    pts = []
    wts = []
    spacing = float(world.cfg["geometry"]["block_spacing_m"])
    for i, (x, y) in enumerate(world.block_xy):
        pop = float(world.population[i])
        # Concurrent active share of population (frozen modeling choice).
        active = max(pop * 0.10, float(n_per))
        if fidelity == "low":
            # Deterministic offsets (reproducible analytic twin).
            offsets = [
                (0.0, 0.0),
                (0.28 * spacing, 0.10 * spacing),
                (-0.22 * spacing, -0.18 * spacing),
            ][:n_per]
            for dx, dy in offsets:
                pts.append([x + dx, y + dy])
                wts.append(active / n_per)
        else:
            jx = rng.uniform(-0.4 * spacing, 0.4 * spacing, size=n_per)
            jy = rng.uniform(-0.4 * spacing, 0.4 * spacing, size=n_per)
            for dx, dy in zip(jx, jy):
                pts.append([x + float(dx), y + float(dy)])
                wts.append(active / n_per)
    return np.asarray(pts, dtype=float), np.asarray(wts, dtype=float)


def _site_arrays(sites: list[Site]) -> dict[str, np.ndarray]:
    return {
        "xy": np.array([[s.x, s.y] for s in sites], dtype=float),
        "freq": np.array([s.freq_ghz for s in sites], dtype=float),
        "h": np.array([s.height_m for s in sites], dtype=float),
        "pmax": np.array([s.p_max_w for s in sites], dtype=float),
        "bw": np.array([s.bw_mhz for s in sites], dtype=float) * 1e6,
        "scen": np.array([s.scenario for s in sites], dtype=int),
        "p0": np.array([s.p0_w for s in sites], dtype=float),
        "dp": np.array([s.dp for s in sites], dtype=float),
        "gain": np.array([s.gain_dbi for s in sites], dtype=float),
        "ids": [s.site_id for s in sites],
    }


def evaluate_tech_day(
    world: CampaignWorld,
    sites: list[Site],
    *,
    power_frac: float,
    spectrum_split: tuple[float, float],
    day: int,
    rng: np.random.Generator,
    fidelity: Fidelity,
    subscribers: float,
) -> DayTech:
    """Serve one day of slots; return daily aggregates q and EARTH energy."""
    cfg = world.cfg
    caps = cfg["caps"]
    slots = int(cfg["slots_per_day"])
    horizon = int(cfg["horizon_days"])
    slot_s = 86400.0 / slots
    if not sites:
        return DayTech(0.0, {}, 0.0, 0.0, 0.0, 0.0, False)

    ue_xy, ue_w = _ue_positions(world, rng, fidelity)
    arr = _site_arrays(sites)
    n_ue = len(ue_xy)
    n_bs = len(sites)
    noise = _noise_psd_w_hz()

    # Association: strongest average RSRP proxy (geometry only), held across slots.
    dist = np.linalg.norm(ue_xy[:, None, :] - arr["xy"][None, :, :], axis=2)
    dist = np.maximum(dist, 1.0)

    # Precompute mean path loss for association (no shadowing draw).
    pl_assoc = np.zeros((n_ue, n_bs))
    for j, s in enumerate(sites):
        if fidelity == "low":
            pl_assoc[:, j] = closed_form_pl_db(dist[:, j], s.freq_ghz) + atmospheric_loss_db(
                dist[:, j], s.freq_ghz
            )
        else:
            p_los = los_probability(dist[:, j], s.scenario)
            # Expected PL ≈ P_LOS * PL_LOS + (1-P_LOS) * PL_NLOS
            pl_l = tr38901_pl_db(dist[:, j], s.freq_ghz, s.height_m, 1.5, np.ones(n_ue, bool), s.scenario)
            pl_n = tr38901_pl_db(dist[:, j], s.freq_ghz, s.height_m, 1.5, np.zeros(n_ue, bool), s.scenario)
            pl_assoc[:, j] = p_los * pl_l + (1.0 - p_los) * pl_n + atmospheric_loss_db(dist[:, j], s.freq_ghz)
    # Include antenna gain so mmWave / sub-THz sites can offload the macro.
    rsrp_proxy = (
        10 * np.log10(arr["pmax"][None, :] * power_frac + 1e-30)
        + arr["gain"][None, :]
        - pl_assoc
    )
    # Rate-aware association: bias toward bandwidth so densification matters.
    snr_lin = 10 ** (
        (rsrp_proxy - (-174 + 10 * np.log10(arr["bw"]) + NOISE_FIG_DB)) / 10.0
    )
    se_hat = shannon_se(
        10 * np.log10(snr_lin + 1e-30), atten=1.0 if fidelity == "low" else 0.75
    )
    rate_hat = arr["bw"][None, :] * se_hat
    assoc = np.argmax(rate_hat, axis=1)

    # Handover rate proxy: fraction of UE weight near a cell-edge (two strong sites).
    top2 = np.partition(rsrp_proxy, -2, axis=1)[:, -2:]
    edge = (top2[:, 1] - top2[:, 0]) < 2.0
    r_ho = float(np.average(edge.astype(float), weights=ue_w))

    # Busy-hour demand: daily bytes concentrated so slot rates stress the RAN.
    # Low is optimistic (search); high is stricter (confirm). Tuned so the freeze
    # initial pair misses q_min on both, one–two small cells recover on low, and
    # high still flips a fraction of those plans.
    busy_factor = 2.15 if fidelity == "low" else 1.62
    demand_bits_day = (
        bytes_per_sub(cfg, day, horizon) * max(subscribers, 1.0) * 8.0 * busy_factor
    )
    demand_bits_slot = demand_bits_day / slots
    ue_demand_bits = demand_bits_slot * (ue_w / ue_w.sum())

    emb_share, urllc_share = spectrum_split
    served_bits = np.zeros(n_ue)
    urllc_ok = np.zeros(n_ue)
    load_acc = np.zeros(n_bs)
    n_on_cell = np.bincount(assoc, minlength=n_bs).astype(float)
    n_on_cell = np.maximum(n_on_cell, 1.0)

    atten = 1.0 if fidelity == "low" else 0.75  # high: TR 36.942-style attenuation

    for _slot in range(slots):
        gain = np.zeros((n_ue, n_bs))
        for j, s in enumerate(sites):
            if fidelity == "low":
                pl = closed_form_pl_db(dist[:, j], s.freq_ghz) + atmospheric_loss_db(
                    dist[:, j], s.freq_ghz
                )
                pl = pl + rng.normal(0.0, 2.0, size=n_ue)
            else:
                p_los = los_probability(dist[:, j], s.scenario)
                los = rng.random(n_ue) < p_los
                pl = tr38901_pl_db(
                    dist[:, j], s.freq_ghz, s.height_m, 1.5, los, s.scenario
                )
                pl = pl + atmospheric_loss_db(dist[:, j], s.freq_ghz)
                sigma = np.where(los, 2.5, 4.0)
                pl = pl + rng.normal(0.0, 1.0, size=n_ue) * sigma
            tx_w = s.p_max_w * power_frac * (10 ** (s.gain_dbi / 10.0))
            gain[:, j] = tx_w * 10 ** (-pl / 10.0)

        rx = gain
        # Low: noise-limited analytic link.
        # High: partial other-cell interference (activity factor), not full-buffer.
        if fidelity == "high":
            activity = 0.35
            interf = activity * (rx.sum(axis=1, keepdims=True) - rx)
        else:
            interf = 0.0
        noise_w = noise * arr["bw"][None, :]
        sinr = rx / (interf + noise_w + 1e-30)
        sinr_db = 10 * np.log10(sinr + 1e-30)
        se = shannon_se(sinr_db, atten=atten)

        rate_emb = arr["bw"][None, :] * emb_share * se / n_on_cell[None, :]
        rate_u = arr["bw"][None, :] * urllc_share * se / n_on_cell[None, :]
        for i in range(n_ue):
            j = int(assoc[i])
            re = float(rate_emb[i, j])
            ru = float(rate_u[i, j])
            served_bits[i] += (0.8 * re + 0.2 * ru) * slot_s
            need_u = float(caps["rate_urllc_mbps"]) * 1e6
            latency_s = 1000.0 / max(ru, 1e-12)
            urllc_ok[i] += (
                1.0
                if (ru >= need_u and latency_s <= float(caps["latency_ms"]) / 1000.0)
                else 0.0
            )
            want = float(ue_demand_bits[i] / slot_s)
            load_acc[j] += min(1.0, want / max(re + ru, 1.0))

    q_ue = np.clip(served_bits / np.maximum(ue_demand_bits * slots, 1.0), 0.0, 1.0)
    urllc_share_ok = urllc_ok / slots
    q_ue = q_ue * (0.75 + 0.25 * urllc_share_ok)
    q = float(np.average(q_ue, weights=ue_w))

    avg_load = load_acc / slots
    energy = {}
    e_total = 0.0
    for j, s in enumerate(sites):
        p_w = s.p0_w + s.dp * s.p_max_w * power_frac * max(float(avg_load[j]), 0.05)
        e_j = p_w * 86400.0
        energy[s.site_id] = e_j
        e_total += e_j

    mean_rate = float(np.average(served_bits / (slots * slot_s) / 1e6, weights=ue_w))
    urllc_ok_share = float(np.average(urllc_share_ok, weights=ue_w))
    tech_ok = (
        q >= float(caps["q_min"])
        and e_total <= float(caps["e_max_j"])
        and r_ho <= float(caps["r_ho_max"])
        and urllc_ok_share >= 0.5
    )
    return DayTech(
        q=q,
        energy_j_by_site=energy,
        e_total_j=e_total,
        r_ho=r_ho,
        mean_rate_mbps=mean_rate,
        urllc_ok_share=urllc_ok_share,
        tech_ok=tech_ok,
    )


def simulate_horizon(
    world: CampaignWorld,
    plan: dict[str, Any],
    *,
    fidelity: Fidelity,
    seed: int,
    q_override: float | None = None,
) -> dict[str, Any]:
    """Roll the twin over the horizon under a fixed multi-day plan.

    plan = {
      "builds": list[list[str]],  # site ids built on each day (after start)
      "power_frac": list[float] | float,
      "spectrum": list[tuple[float,float]] | tuple,
    }
    If q_override is set (Condition B search), technical q is replaced for economy
    during the roll, but tech_ok still uses the true map when evaluating.
    """
    cfg = world.cfg
    horizon = int(cfg["horizon_days"])
    rng = np.random.default_rng(seed)

    installed_ids = set(world.initial_installed)
    cash = float(cfg["initial"]["cash"])
    subscribers = float(cfg["initial"]["subscribers"])
    q_sat = 0.85
    degradation = 0.2

    days = []
    cash_fail = False
    rate_fail = False
    energy_fail = False

    for t in range(horizon):
        builds = plan["builds"][t] if t < len(plan["builds"]) else []
        power = plan["power_frac"][t] if isinstance(plan["power_frac"], list) else plan["power_frac"]
        spectrum = plan["spectrum"][t] if isinstance(plan["spectrum"], list) else plan["spectrum"]
        spectrum = (float(spectrum[0]), float(spectrum[1]))

        built_sites = []
        for sid in builds:
            if sid not in installed_ids and sid in world.site_index:
                installed_ids.add(sid)
                built_sites.append(world.sites[world.site_index[sid]])

        installed = [world.sites[world.site_index[s]] for s in sorted(installed_ids)]
        tech = evaluate_tech_day(
            world,
            installed,
            power_frac=float(power),
            spectrum_split=spectrum,
            day=t,
            rng=rng,
            fidelity=fidelity,
            subscribers=subscribers,
        )
        q_for_eco = float(q_override) if q_override is not None else tech.q
        eco = step_economy(
            world,
            cash=cash,
            subscribers=subscribers,
            q_sat=q_sat,
            degradation=degradation,
            installed=installed,
            built_today=built_sites,
            sold_today=[],
            q=q_for_eco,
            energy_j_by_site=tech.energy_j_by_site,
            day=t,
        )
        if not tech.tech_ok:
            rate_fail = True
        if not eco.cash_ok:
            cash_fail = True
        if tech.e_total_j > float(cfg["caps"]["e_max_j"]):
            energy_fail = True

        joint_ok = tech.tech_ok and eco.cash_ok
        days.append(
            {
                "day": t,
                "q": tech.q,
                "q_eco": q_for_eco,
                "e_j": tech.e_total_j,
                "r_ho": tech.r_ho,
                "cash": eco.cash,
                "cash_next": eco.cash_next,
                "subscribers": eco.subscribers,
                "capex": eco.capex,
                "tech_ok": tech.tech_ok,
                "cash_ok": eco.cash_ok,
                "joint_ok": joint_ok,
                "builds": list(builds),
            }
        )
        cash = eco.cash_next
        subscribers = eco.subscribers_next
        q_sat = eco.q_sat
        degradation = eco.degradation

    accepted = (not cash_fail) and (not rate_fail)
    return {
        "fidelity": fidelity,
        "cash_fail": cash_fail,
        "rate_fail": rate_fail,
        "energy_fail": energy_fail,
        "accepted": accepted,
        "final_cash": cash,
        "final_subscribers": subscribers,
        "days": days,
    }
