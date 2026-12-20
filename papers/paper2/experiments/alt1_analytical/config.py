"""Load campaign freeze and apply scenario overrides."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
FREEZE_PATH = ROOT.parent / "campaign_freeze.json"

# EARTH-style static + load slope (W). P_in = P0 + dp * P_tx.
# Tuned to freeze p_max_w; slopes follow Auer et al. order-of-magnitude.
EARTH = {
    "macro": {"p0_w": 130.0, "dp": 4.7, "height_m": 25.0, "gain_dbi": 17.0, "scenario": 0},
    "small": {"p0_w": 56.0, "dp": 2.6, "height_m": 10.0, "gain_dbi": 26.0, "scenario": 1},
    "subthz": {"p0_w": 38.0, "dp": 2.0, "height_m": 6.0, "gain_dbi": 32.0, "scenario": 1},
}

NOISE_FIG_DB = 7.0
N0_DBM_HZ = -174.0
UE_HEIGHT_M = 1.5
UE_GAIN_DBI = 0.0
PACKET_BITS_URLLC = 1000
SHADOW_STD_DB = {"macro": 4.0, "small": 4.0, "subthz": 6.0}

# Condition B: fixed served-demand score (no TR 38.901 / interference).
Q_TILDE = 0.95


def load_freeze(path: Path | None = None) -> dict[str, Any]:
    with open(path or FREEZE_PATH, encoding="utf-8") as f:
        return json.load(f)


def scenario_cfg(freeze: dict[str, Any], scenario: str) -> dict[str, Any]:
    """Deep-copy freeze and merge scenario_overrides[scenario]."""
    cfg = copy.deepcopy(freeze)
    overrides = cfg.get("scenario_overrides", {}).get(scenario, {})
    for key, val in overrides.items():
        if isinstance(val, dict) and isinstance(cfg.get(key), dict):
            cfg[key] = {**cfg[key], **val}
        else:
            cfg[key] = val
    cfg["scenario"] = scenario
    return cfg
