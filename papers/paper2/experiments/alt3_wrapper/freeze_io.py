"""Load the shared campaign freeze and apply scenario overrides."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

FREEZE_PATH = Path(__file__).resolve().parent.parent / "campaign_freeze.json"


def load_freeze(path: Path | None = None) -> dict[str, Any]:
    p = path or FREEZE_PATH
    with p.open() as f:
        return json.load(f)


def scenario_config(freeze: dict[str, Any], scenario: str) -> dict[str, Any]:
    cfg = copy.deepcopy(freeze)
    overrides = freeze.get("scenario_overrides", {}).get(scenario, {})
    for key, val in overrides.items():
        if isinstance(val, dict) and isinstance(cfg.get(key), dict):
            cfg[key] = {**cfg[key], **val}
        else:
            cfg[key] = val
    cfg["scenario"] = scenario
    return cfg


def seed_for_run(freeze: dict[str, Any], run_idx: int) -> int:
    return int(freeze["seed_base"]) + int(run_idx)
