"""TR 38.901-style closed-form path loss without ray tracing.

LOS is drawn from the statistical Pr_LOS(d) formulas (UMa / UMi), not
from building ray casting. Shadowing is i.i.d. log-normal per link/slot.
"""

from __future__ import annotations

import numpy as np

from .config import EARTH, NOISE_FIG_DB, N0_DBM_HZ, SHADOW_STD_DB, UE_GAIN_DBI, UE_HEIGHT_M


def pr_los(d2d_m: np.ndarray, scenario: int) -> np.ndarray:
    """TR 38.901 LOS probability. scenario 0=UMa, 1=UMi-Street Canyon."""
    d = np.maximum(d2d_m, 1.0)
    if scenario == 0:
        # UMa outdoor
        return np.minimum(18.0 / d, 1.0) * (1.0 - np.exp(-d / 63.0)) + np.exp(-d / 63.0)
    # UMi
    return np.minimum(18.0 / d, 1.0) * (1.0 - np.exp(-d / 36.0)) + np.exp(-d / 36.0)


def pathloss_db(
    d2d_m: np.ndarray,
    fc_ghz: float,
    h_bs: float,
    los: np.ndarray,
    scenario: int,
) -> np.ndarray:
    """TR 38.901 Table 7.4.1-1 path loss (dB)."""
    d3d = np.sqrt(d2d_m ** 2 + (h_bs - UE_HEIGHT_M) ** 2)
    d3d = np.maximum(d3d, 10.0)
    lf = np.log10(fc_ghz)
    ld = np.log10(d3d)
    if scenario == 0:
        pl_los = 28.0 + 22.0 * ld + 20.0 * lf
        pl_nlos = np.maximum(pl_los, 13.54 + 39.08 * ld + 20.0 * lf - 0.6 * (UE_HEIGHT_M - 1.5))
    else:
        pl_los = 32.4 + 21.0 * ld + 20.0 * lf
        pl_nlos = np.maximum(pl_los, 22.4 + 35.3 * ld + 21.3 * lf - 0.3 * (UE_HEIGHT_M - 1.5))
    return np.where(los, pl_los, pl_nlos)


def atmospheric_loss_db(d2d_m: np.ndarray, fc_ghz: float) -> np.ndarray:
    """Order-of-magnitude gaseous absorption (dB) for mmWave / sub-THz."""
    if fc_ghz > 100.0:
        alpha = 1.5
    elif fc_ghz > 20.0:
        alpha = 0.12
    else:
        alpha = 0.0
    return alpha * d2d_m / 1000.0


def noise_power_w(bw_hz: float) -> float:
    n0_w = 10 ** ((N0_DBM_HZ - 30.0) / 10.0)  # W/Hz
    nf = 10 ** (NOISE_FIG_DB / 10.0)
    return n0_w * nf * max(bw_hz, 1.0)


def link_gain(
    d2d_m: np.ndarray,
    ctype: str,
    fc_ghz: float,
    rng: np.random.Generator,
) -> np.ndarray:
    """Linear power gain (UE←BS) including antenna gains and shadowing."""
    meta = EARTH[ctype]
    pr = pr_los(d2d_m, meta["scenario"])
    los = rng.random(d2d_m.shape) < pr
    pl = pathloss_db(d2d_m, fc_ghz, meta["height_m"], los, meta["scenario"])
    pl = pl + atmospheric_loss_db(d2d_m, fc_ghz)
    shadow = rng.normal(0.0, SHADOW_STD_DB[ctype], size=d2d_m.shape)
    rx_db = -pl - shadow + meta["gain_dbi"] + UE_GAIN_DBI
    return 10 ** (rx_db / 10.0)


def shannon_rate_bps(sinr: np.ndarray, bw_hz: float | np.ndarray) -> np.ndarray:
    """Attenuated Shannon (TR 36.942 Annex A style): 0.75 log2(1+SINR)."""
    se = 0.75 * np.log2(1.0 + np.maximum(sinr, 0.0))
    se = np.minimum(se, 7.4)
    se = np.where(sinr < 10 ** (-9.5 / 10.0), 0.0, se)
    return se * bw_hz
