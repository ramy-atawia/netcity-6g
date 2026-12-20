# Paper 1 — 50-run pico campaign

Extends `../pico_s0.py` to 50 seeds under conditions A / B / C.

```bash
python3 run_campaign50.py
```

Writes `results.json` (mean objective, constraint-violation share, elapsed time,
and whether each mean is within 1% via relative SEM) and documents the run in
`NOTES.md`. Condition B used a seeded heuristic proposer (no LLM). Do not fill
letter TBD tables unless asked.
