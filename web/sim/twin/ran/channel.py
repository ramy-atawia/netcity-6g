"""Radio propagation per 3GPP TR 38.901 (UMa / UMi-Street Canyon).

Line-of-sight is not drawn from the statistical LOS probability: it is
ray-traced against the actual building footprints and heights of the twin, so
buildings cast real radio shadows. Shadow fading is spatially consistent
(a smoothed random field per site), as recommended in TR 38.901 §7.6.3.
"""

from __future__ import annotations

import numpy as np

C = 3e8
LOS_CHUNK = 32


def los_mask(ue_xy: np.ndarray, ue_h: float, cell_xy: np.ndarray, cell_h: np.ndarray, boxes: np.ndarray) -> np.ndarray:
    """Return a (N, M) boolean matrix: True when UE n sees cell m unobstructed.

    For each UE->cell ray we find the 2D slab-intersection with every building
    box; the ray is blocked if the building is taller than the ray height at
    the entry point (the ray rises monotonically from UE towards the mast).
    """
    n, m = len(ue_xy), len(cell_xy)
    if n == 0 or m == 0 or len(boxes) == 0:
        return np.ones((n, m), dtype=bool)
    # Buildings lower than the handset can't block anything; processing UEs in chunks keeps the
    # (UE, cell, building) temporaries in cache, which is about twice as fast as one big broadcast.
    boxes = boxes[boxes[:, 4] > ue_h]
    bx0, by0, bx1, by1, bh = (boxes[:, i].astype(np.float32)[None, None, :] for i in range(5))
    out = np.empty((n, m), dtype=bool)
    for s in range(0, n, LOS_CHUNK):
        u = ue_xy[s:s + LOS_CHUNK].astype(np.float32)
        ox, oy = u[:, 0][:, None, None], u[:, 1][:, None, None]
        dx = (cell_xy[:, 0][None, :] - u[:, 0][:, None])[:, :, None].astype(np.float32)
        dy = (cell_xy[:, 1][None, :] - u[:, 1][:, None])[:, :, None].astype(np.float32)
        ix = 1 / np.where(np.abs(dx) < 1e-6, 1e-6, dx)
        iy = 1 / np.where(np.abs(dy) < 1e-6, 1e-6, dy)
        tx0, tx1 = (bx0 - ox) * ix, (bx1 - ox) * ix
        ty0, ty1 = (by0 - oy) * iy, (by1 - oy) * iy
        t_enter = np.maximum(np.minimum(tx0, tx1), np.minimum(ty0, ty1))
        t_exit = np.minimum(np.maximum(tx0, tx1), np.maximum(ty0, ty1))
        hit = (t_enter < t_exit) & (t_exit > 0) & (t_enter < 1)
        np.clip(t_enter, 0, 1, out=t_enter)
        ray_h = ue_h + (cell_h[None, :, None] - ue_h) * t_enter
        out[s:s + LOS_CHUNK] = ~(hit & (bh > ray_h)).any(axis=2)
    return out


def pathloss_db(d2d: np.ndarray, fc_ghz: np.ndarray, h_bs: np.ndarray, h_ut: float,
                los: np.ndarray, scenario: np.ndarray) -> np.ndarray:
    """TR 38.901 Table 7.4.1-1 path loss. scenario: 0 = UMa, 1 = UMi."""
    d3d = np.sqrt(d2d ** 2 + (h_bs - h_ut) ** 2)
    d3d = np.maximum(d3d, 10.0)
    lf = np.log10(fc_ghz)
    ld = np.log10(d3d)
    uma_los = 28.0 + 22.0 * ld + 20.0 * lf
    uma_nlos = np.maximum(uma_los, 13.54 + 39.08 * ld + 20.0 * lf - 0.6 * (h_ut - 1.5))
    umi_los = 32.4 + 21.0 * ld + 20.0 * lf
    umi_nlos = np.maximum(umi_los, 22.4 + 35.3 * ld + 21.3 * lf - 0.3 * (h_ut - 1.5))
    pl_los = np.where(scenario == 0, uma_los, umi_los)
    pl_nlos = np.where(scenario == 0, uma_nlos, umi_nlos)
    return np.where(los, pl_los, pl_nlos)


def atmospheric_loss_db(d2d: np.ndarray, fc_ghz: np.ndarray) -> np.ndarray:
    """Gaseous absorption (ITU-R P.676 order-of-magnitude, dB/km) for mmWave/sub-THz."""
    alpha = np.where(fc_ghz > 100, 1.5, np.where(fc_ghz > 20, 0.12, 0.0))
    return alpha * d2d / 1000.0


class ShadowField:
    """Spatially consistent log-normal shadowing, one smooth field per site."""

    def __init__(self, extent: float, res: float = 25.0, seed: int = 3):
        self.res = res
        self.n = int(extent / res) + 2
        self.rng = np.random.default_rng(seed)
        self.fields: dict[int, np.ndarray] = {}

    def _field(self, cell_id: int) -> np.ndarray:
        f = self.fields.get(cell_id)
        if f is None:
            raw = self.rng.standard_normal((self.n, self.n))
            k = np.array([0.25, 0.5, 0.25])
            for _ in range(2):
                raw = np.apply_along_axis(lambda r: np.convolve(r, k, mode="same"), 0, raw)
                raw = np.apply_along_axis(lambda r: np.convolve(r, k, mode="same"), 1, raw)
            f = raw / (raw.std() + 1e-9)
            self.fields[cell_id] = f
        return f

    def sample(self, cell_ids: list[int], xy: np.ndarray) -> np.ndarray:
        ix = np.clip((xy[:, 0] / self.res).astype(int), 0, self.n - 1)
        iy = np.clip((xy[:, 1] / self.res).astype(int), 0, self.n - 1)
        out = np.zeros((len(xy), len(cell_ids)), dtype=np.float32)
        for j, cid in enumerate(cell_ids):
            out[:, j] = self._field(cid)[ix, iy]
        return out


def spectral_efficiency(sinr_db: np.ndarray, max_se: float | np.ndarray = 7.4) -> np.ndarray:
    """Attenuated Shannon bound (3GPP TR 36.942 Annex A style)."""
    sinr = 10 ** (np.clip(sinr_db, -20, 50) / 10)
    se = 0.75 * np.log2(1 + sinr)
    se = np.minimum(se, max_se)
    return np.where(sinr_db < -9.5, 0.0, se)
