"""Fixed urban block geometry and candidate base-station sites."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np


@dataclass(frozen=True)
class Site:
    sid: str
    ctype: str  # macro | small | subthz
    x: float
    y: float
    freq_ghz: float
    build_cost: float
    fixed_opex: float
    p_max_w: float
    bw_mhz: float
    initially_installed: bool = False


@dataclass(frozen=True)
class Geometry:
    block_xy: np.ndarray  # (B, 2)
    population: np.ndarray  # (B,)
    sites: tuple[Site, ...]

    @property
    def n_blocks(self) -> int:
        return int(self.block_xy.shape[0])


def _grid_xy(n_blocks: int, spacing: float) -> np.ndarray:
    side = int(np.ceil(np.sqrt(n_blocks)))
    pts = []
    for i in range(side):
        for j in range(side):
            if len(pts) >= n_blocks:
                break
            pts.append((j * spacing, i * spacing))
        if len(pts) >= n_blocks:
            break
    return np.asarray(pts, dtype=float)


def build_geometry(cfg: dict[str, Any]) -> Geometry:
    g = cfg["geometry"]
    cands = cfg["candidates"]
    initial = set(cfg["initial"]["installed"])
    block_xy = _grid_xy(int(g["n_blocks"]), float(g["block_spacing_m"]))
    pop = np.full(len(block_xy), float(g["population_per_block"]))

    # Place sites near block centres: macros at centre, small/subthz around.
    cx, cy = block_xy.mean(axis=0)
    sites: list[Site] = []

    def add(ctype: str, idx: int, x: float, y: float) -> None:
        spec = cands[ctype]
        sid = f"{ctype}_{idx}"
        sites.append(
            Site(
                sid=sid,
                ctype=ctype,
                x=x,
                y=y,
                freq_ghz=float(spec["freq_ghz"]),
                build_cost=float(spec["build_cost"]),
                fixed_opex=float(spec["fixed_opex"]),
                p_max_w=float(spec["p_max_w"]),
                bw_mhz=float(spec["bw_mhz"]),
                initially_installed=sid in initial,
            )
        )

    # 1 macro at service-area centre
    n_macro = int(cands["macro"]["n"])
    for i in range(n_macro):
        add("macro", i, cx + 5.0 * i, cy)

    # 4 small cells at mid-edge / near corners of the block grid
    n_small = int(cands["small"]["n"])
    xs = block_xy[:, 0]
    ys = block_xy[:, 1]
    xmin, xmax = float(xs.min()), float(xs.max())
    ymin, ymax = float(ys.min()), float(ys.max())
    small_pos = [
        (xmin, cy),
        (xmax, cy),
        (cx, ymin),
        (cx, ymax),
    ]
    for i in range(n_small):
        x, y = small_pos[i % len(small_pos)]
        add("small", i, x, y)

    # 4 sub-THz near denser inner offsets
    n_sub = int(cands["subthz"]["n"])
    sub_pos = [
        (xmin + 30.0, ymin + 30.0),
        (xmax - 30.0, ymin + 30.0),
        (xmin + 30.0, ymax - 30.0),
        (xmax - 30.0, ymax - 30.0),
    ]
    for i in range(n_sub):
        x, y = sub_pos[i % len(sub_pos)]
        add("subthz", i, x, y)

    return Geometry(block_xy=block_xy, population=pop, sites=tuple(sites))


def site_by_id(geom: Geometry) -> dict[str, Site]:
    return {s.sid: s for s in geom.sites}
