# Alternative 3 — discrete-event radio + economic wrapper

## What this build is

System-level / slot-level radio map exporting daily \(q_t\) and EARTH energy into the letter’s cash/churn wrapper. Same A/B/C protocol and freeze candidate space as the campaign file.

## Radio (`radio_des.py`)

Richer than a pure closed-form stand-in:

| Piece | Implementation |
|---|---|
| Path loss | 3GPP TR 38.901 UMa / UMi formulas (from `web/sim/twin/ran/channel.py` ideas) |
| LOS | TR 38.901 LOS probability; optional geometric blockage on mmWave / sub-THz only |
| Interference | Load-coupled, same-tier, time-varying across slots (EMA of PRB util) |
| Resource allocation | Per-slot max-min fair scheduling with freeze spectrum splits (eMBB / URLLC) |
| Energy | EARTH static + load slope (`web/sim/twin/ran/cells.py` coefficients) |
| Mobility / HO | Fixed UE sample for the day; A3-style hysteresis; \(r^{\mathrm{HO}}\) over slots |

**Not used (deps heavy):** SUMO road traffic, ns-3, full twin engine. UE positions are synthetic samples on the freeze block grid. Demand uses freeze daily bytes/sub with a peak-to-average factor (`PEAK_TO_AVG = 3.5`) so slot load stresses capacity the way densification narratives require.

## Economy (`economy.py`)

Matches letter equations with freeze parameters:

- \(R_t = \rho M_t q_t\)
- \(O_t = \sum (c_n + \eta e_{n,t} + m_n(W)) +\) rent/backhaul proxies
- \(K_{t+1} = K_t + R_t - O_t - I_t^{+} + I_t^{-}\)
- Churn \(\Delta M\) via logistic in \((q_t - q^{\mathrm{riv}}_t)\), plus freeze new-market / exit flows
- Biz constraints: \(I_t^{+} \le K_t\) and \(K_{t+\tau} \ge 0\)

## A / B / C protocol

Finite sticky candidate plans from the freeze short list:

- Build sets: empty, singles, pairs, triples, and all-remaining
- × `power_levels` × `spectrum_splits` (780 plans on S1)

| Condition | Accepts a plan when | Fail shares (on accepted plans, denom = all candidates) |
|---|---|---|
| **A** | Real tech constraints hold all days | `cash_fail` if real cash path violates bizcon |
| **B** | Cash path OK under optimistic \(\tilde q\) / nominal energy (no radio physics) | `rate_fail` if real tech then misses caps |
| **C** | Real tech **and** real cash both hold | Both fail shares 0 by construction |

Seeds: `seed_base + run_idx`, `n_runs = 50`. Scenario **S1_short_list** required; S2/S3 optional (`--scenario`).

## How to run

```bash
python3 run_campaign.py --scenario S1_short_list
python3 run_campaign.py --scenario S1_short_list --n-runs 2 --workers 1  # smoke
```

Writes `results.json` (freeze schema) and `results_detail.json` (per-seed).

## Reuse note

Ideas ported from `web/sim/twin/ran/` (path loss, EARTH, max-min scheduling, band priority). No import dependency on the twin package so the campaign stays runnable with only NumPy.
