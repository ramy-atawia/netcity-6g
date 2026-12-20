#!/usr/bin/env python3
"""CLI: run Alternative 4 S1 campaign (50 seeds) and write results.json."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# Allow `python run.py` without installing a package.
sys.path.insert(0, str(ROOT.parent))

from alt4_agent.campaign import run_campaign  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--n-runs", type=int, default=None, help="override freeze n_runs")
    p.add_argument("--scenario", default="S1_short_list")
    p.add_argument("--out", type=Path, default=ROOT / "results.json")
    args = p.parse_args()
    result = run_campaign(n_runs=args.n_runs, scenario=args.scenario, out_path=args.out)
    print(json.dumps({k: result[k] for k in result if k != "diagnostics"}, indent=2))
    print("wrote", args.out)


if __name__ == "__main__":
    main()
