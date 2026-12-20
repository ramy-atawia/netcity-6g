# Alt5 — multi-fidelity couple (search low, confirm high)

## Role

Alternative 5 from the letter: **search** A/B/C under the analytical stand-in (Alt1 family), **confirm** every returned plan on a denser TR 38.901-style map (Alt2 stand-in). Metrics in `results.json` are high-fidelity post-checks. `confirm_flip_share` counts plans that are jointly feasible on low but not on high.

## Twins

| Twin | Path loss | Fading / LOS | Interference | Energy | Cash / churn |
|---|---|---|---|---|---|
| **Low (search)** | Closed-form log-distance + clutter | Light Gaussian fade | Noise-limited | EARTH-style | Shared stock-and-flow |
| **High (confirm)** | TR 38.901 UMa/UMi | LOS probability + shadowing | Partial other-cell activity | EARTH-style | Same cash model on confirmed daily \(q_t, e_{n,t}\) |

Antenna gains (macro / small / sub-THz) follow the twin cell table so mmWave/sub-THz can offload.

## Fidelity gap vs letter Alt2

This confirm twin is **not** a full standards stack:

- No SUMO road traffic / mobility trace (static busy-hour UE samples per block).
- LOS is **statistical** (TR 38.901 probability), not ray-traced against building meshes.
- Scheduler is equal-share per cell, not a full O-RAN MAC.
- Interference uses a fixed other-cell activity factor, not a full-buffer multi-cell calendar.

It is denser and standards-closer than the analytical search twin, and enough to expose confirmation flips. A later Alt2/Alt3 backend can replace the confirm map without changing the couple protocol.

## Protocol

1. Freeze: `../campaign_freeze.json`, scenario `S1_short_list`, 50 seeds (`seed_base + run`).
2. **A**: technical-only search on low — over-provisions every remaining candidate at max power (cash ignored).
3. **B**: techno-economic-only search on low — cash under fixed \(\tilde{q}\), no radio map in the search score.
4. **C**: joint search on low — build only while cash and rate both hold.
5. Each returned plan is re-scored on **high** for `cash_fail`, `rate_fail`, and joint `accepted`.
6. Flip: joint-accepted on low, not joint-accepted on high.

## How to run

```bash
python3 -m papers.paper2.experiments.alt5_couple.run_campaign
# or a short smoke:
python3 -m papers.paper2.experiments.alt5_couple.run_campaign --n-runs 2
```

Writes `results.json` (freeze schema + `confirm_flip_share`) and `results_full.json` (per-run detail).

## S1 results (50 seeds, `seed_base=20261220`)

High-fidelity post-checks of plans searched on the analytical twin:

| Condition | cash_fail | rate_fail | accepted |
|---|---:|---:|---:|
| A (tech only) | 1.00 | 1.00 | 0.00 |
| B (TEA only) | 0.00 | 0.98 | 0.02 |
| C (TE-NDT) | 0.00 | 0.12 | 0.88 |

- **confirm_flip_share** = 0.04 overall (0.12 on C; A/B never jointly accepted on low).
- H1 (cash): A fails cash on every confirmed plan; C does not.
- H2 (rate): B almost always misses the rate cap on confirm; C’s residual 0.12 is confirmation noise/flips, not search-side acceptance of infeasible radio.
- `within_1pct_band` is false: with n=50, Bernoulli SEM for intermediate shares (e.g. C rate_fail 0.12) exceeds the freeze 0.01 absolute band; extremes (0/1) are stable.
