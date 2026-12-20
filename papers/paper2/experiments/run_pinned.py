#!/usr/bin/env python3
"""Run the pinned A/B/C campaign. Letter TBD cells are not written."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from twin.campaign import run_scenario

ROOT = Path(__file__).resolve().parent
FREEZE = ROOT / "campaign_freeze.json"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=None)
    parser.add_argument("--scenarios", nargs="+", default=["S1_short_list"])
    parser.add_argument("--tag", default="pinned")
    args = parser.parse_args()
    freeze = json.loads(FREEZE.read_text())
    n_runs = args.seeds if args.seeds is not None else int(freeze["n_runs"])
    digest = hashlib.sha256(FREEZE.read_bytes()).hexdigest()[:12]
    for scenario in args.scenarios:
        result = run_scenario(FREEZE, scenario, n_runs, int(freeze["seed_base"]))
        result["freeze_sha256_12"] = digest
        result["campaign_id"] = freeze["campaign_id"]
        out_dir = ROOT / "pinned_runs"
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{args.tag}_{scenario}.json"
        # Drop per-seed lists from the published file; keep a slim sidecar.
        slim = json.loads(json.dumps(result))
        seeds = {}
        for alt, block in slim["alts"].items():
            seeds[alt] = block.pop("per_seed", None)
        path.write_text(json.dumps(slim, indent=2))
        (out_dir / f"{args.tag}_{scenario}_seeds.json").write_text(json.dumps(seeds))
        print(scenario, "candidates", result["n_candidates"], "->", path)


if __name__ == "__main__":
    main()
