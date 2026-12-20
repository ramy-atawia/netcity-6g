# Paper 2 TE-NDT campaign

Shared freeze: `campaign_freeze.json`. Shared twin: `twin/`. Comparison: `COMPARISON.md`.

| Dir | Alternative |
|---|---|
| `pinned_runs/` | Full S1–S3 output of the pinned twin |
| `alt1_analytical/` | Analytical fidelity, S1 slice |
| `alt3_wrapper/` | Slot fidelity, plus C-flat |
| `alt4_agent/` | Heuristic proposer, budget 64, slot map |
| `alt5_couple/` | Analytical search, slot confirmation |

Run `python3 run_pinned.py`. Smarter baselines A+ and B+ on the slot map: `python3 plot_smarter.py`. Parameter regimes: `python3 regimes.py`. Do not edit letter TBD cells from these numbers: the 1% band is not met, and Alt5 fails confirmation.
