"""Shared campaign freeze loader and scenario geometry for Paper 2 Alt5."""

from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parent
FREEZE_PATH = ROOT.parent / "campaign_freeze.json"


def load_freeze(path: Path | None = None) -> dict[str, Any]:
    with open(path or FREEZE_PATH, encoding="utf-8") as f:
        return json.load(f)


def apply_scenario(freeze: dict[str, Any], scenario: str) -> dict[str, Any]:
    cfg = deepcopy(freeze)
    overrides = cfg.get("scenario_overrides", {}).get(scenario, {})
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(cfg.get(key), dict):
            cfg[key] = {**cfg[key], **value}
        else:
            cfg[key] = value
    cfg["scenario"] = scenario
    return cfg


@dataclass(frozen=True)
class Site:
    site_id: str
    kind: str
    x: float
    y: float
    freq_ghz: float
    build_cost: float
    fixed_opex: float
    p_max_w: float
    bw_mhz: float
    height_m: float
    scenario: int  # 0 UMa, 1 UMi
    p0_w: float
    dp: float
    psleep_w: float
    gain_dbi: float


@dataclass
class CampaignWorld:
    cfg: dict[str, Any]
    block_xy: np.ndarray
    population: np.ndarray
    sites: list[Site]
    site_index: dict[str, int]
    initial_installed: frozenset[str]


def _block_grid(n_blocks: int, spacing: float) -> np.ndarray:
    side = int(round(np.sqrt(n_blocks)))
    if side * side != n_blocks:
        raise ValueError(f"n_blocks={n_blocks} is not a square grid")
    xs = (np.arange(side) - (side - 1) / 2.0) * spacing
    ys = (np.arange(side) - (side - 1) / 2.0) * spacing
    xx, yy = np.meshgrid(xs, ys)
    return np.column_stack([xx.ravel(), yy.ravel()]).astype(float)


def _earth_params(kind: str, p_max_w: float) -> tuple[float, int, float, float, float, float]:
    """Return (height_m, scenario, p0_w, dp, psleep_w, gain_dbi) scaled to freeze p_max."""
    if kind == "macro":
        return 25.0, 0, 130.0, 4.7, 75.0, 17.0
    if kind == "small":
        # Scale EARTH static/sleep with freeze p_max relative to a 6.3 W reference.
        scale = p_max_w / 6.3
        return 10.0, 1, 56.0 * scale, 2.6, 39.0 * scale, 26.0
    if kind == "subthz":
        scale = p_max_w / 2.0
        return 6.0, 1, 38.0 * scale, 2.0, 22.0 * scale, 32.0
    raise ValueError(kind)


def _place_sites(cfg: dict[str, Any], block_xy: np.ndarray) -> list[Site]:
    """Place candidates on the block grid: center macro, then small, then sub-THz."""
    cand = cfg["candidates"]
    n_macro = int(cand["macro"]["n"])
    n_small = int(cand["small"]["n"])
    n_sub = int(cand["subthz"]["n"])
    order = (
        ["macro"] * n_macro
        + ["small"] * n_small
        + ["subthz"] * n_sub
    )
    # Prefer central blocks first so the initial macro/small sit near demand.
    center = block_xy.mean(axis=0)
    dist = np.linalg.norm(block_xy - center, axis=1)
    rank = np.argsort(dist)
    sites: list[Site] = []
    counts = {"macro": 0, "small": 0, "subthz": 0}
    for i, kind in enumerate(order):
        # Spread candidates across distinct blocks (wrap if more sites than blocks).
        xy = block_xy[rank[i % len(block_xy)]]
        jitter = {
            "macro": (0.0, 0.0),
            "small": (12.0, -8.0),
            "subthz": (-10.0, 11.0),
        }[kind]
        spec = cand[kind]
        height, scen, p0, dp, psleep, gain = _earth_params(kind, float(spec["p_max_w"]))
        idx = counts[kind]
        counts[kind] += 1
        sites.append(
            Site(
                site_id=f"{kind}_{idx}",
                kind=kind,
                x=float(xy[0] + jitter[0]),
                y=float(xy[1] + jitter[1]),
                freq_ghz=float(spec["freq_ghz"]),
                build_cost=float(spec["build_cost"]),
                fixed_opex=float(spec["fixed_opex"]),
                p_max_w=float(spec["p_max_w"]),
                bw_mhz=float(spec["bw_mhz"]),
                height_m=height,
                scenario=scen,
                p0_w=p0,
                dp=dp,
                psleep_w=psleep,
                gain_dbi=gain,
            )
        )
    return sites


def build_world(cfg: dict[str, Any]) -> CampaignWorld:
    geo = cfg["geometry"]
    block_xy = _block_grid(int(geo["n_blocks"]), float(geo["block_spacing_m"]))
    population = np.full(len(block_xy), float(geo["population_per_block"]))
    sites = _place_sites(cfg, block_xy)
    return CampaignWorld(
        cfg=cfg,
        block_xy=block_xy,
        population=population,
        sites=sites,
        site_index={s.site_id: i for i, s in enumerate(sites)},
        initial_installed=frozenset(cfg["initial"]["installed"]),
    )


def seed_for_run(cfg: dict[str, Any], run_idx: int) -> int:
    return int(cfg["seed_base"]) + int(run_idx)
