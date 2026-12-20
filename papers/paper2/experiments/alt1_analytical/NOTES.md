# Alt1 analytical stand-in — notes

## Twin build

Closed-form TE-NDT used for search/debug of H1–H3 (letter Table `tab:simalt`, Alternative 1).

**Technical map (`tech.py`, `channel.py`)**
- Path loss: 3GPP TR 38.901 Table 7.4.1-1 UMa/UMi formulas; LOS drawn from statistical `Pr_LOS(d)` (no building ray tracing).
- Shadowing: i.i.d. log-normal per link/day + 1 dB slot jitter.
- Atmospheric loss: order-of-magnitude ITU-R P.676-style for mmWave/sub-THz.
- Rate: attenuated Shannon (`0.75 log2(1+SINR)`, TR 36.942 Annex A style).
- Tiers on orthogonal carriers (3.5 / 28 / 140 GHz): interference is same-ctype only.
- Association: max RSRP with tier bias + 3 dB A3-style hysteresis.
- Busy-hour stand-in: ~3.3% of freeze `population_per_block` as UE probes, scaled by `bytes_per_sub_day` growth; eMBB peak SLA starts at 6 Mbps/UE and scales with that demand path. Freeze byte volumes alone are too low for a binding slot-rate test when treated as continuous averages.
- Daily aggregates: `q_t` = mean fraction of UEs meeting eMBB SLA + URLLC rate/latency caps; `{e_n,t}` from EARTH `P_in = P0 + Δp·P_tx·load`.

**Techno-economic map (`biz.py`)**
- Stocks `K_t`, `M_t` with letter updates: `R_t = ρ M_t q_t`, OPEX = fixed + `η e_n` + light degradation, CAPEX/salvage from freeze build costs / `salvage_alpha`.
- Churn: logistic `ΔM(q_t, q_riv_t, Q_t)` with freeze `delta_m_scale` / `logistic_steepness`; exogenous `N±` from freeze.
- Rival quality and demand follow freeze start→end linear paths.
- Constraints enforced in the cash flag: `I+_t ≤ K_t` and `K ≥ 0` over the horizon.
- Freeze numbers for caps/prices/geometry/churn are not altered.

**Candidate grid (`candidates.py`)**
- Fixed short list: optional-site subsets of size ≤2 (S1) or ≤3 (S2/S3), plus all-small / all-subthz / all-optional stress menus.
- Crossed with freeze `power_levels` × `spectrum_splits`. No LLM.

**Conditions (`search.py`)**
- **A**: accept under tech only; pick max mean `q` (then densification); score cash after choose → `cash_fail_share`.
- **B**: accept under cash with fixed `q̃_t = 0.95` and EARTH energy proxy (no interference); pick max terminal cash; re-score with true `F_tech` → `rate_fail_share`.
- **C**: accept joint feasible set only.

## Runtime (this machine)

| Scenario | n_runs | wall time | workers |
|---|---:|---:|---:|
| S1_short_list | 50 | ~116 s | 8 |
| S2_long_horizon | 50 | ~525 s | 8 |
| S3_more_blocks | 50 | ~261 s | 8 |

Reproduce:

```bash
cd papers/paper2/experiments
python3 -m alt1_analytical --scenarios S1_short_list S2_long_horizon S3_more_blocks
```

## 1% band

Jackknife means of `accepted_share` (and of intermediate Bernoulli fail shares) can move by more than freeze `mean_band=0.01` when a single seed is dropped. S1/S2 therefore set `within_1pct_band=false` and record the deviation in `notes`; S3 was within band. Letter TBD tables were not edited.

## Outputs

- `results.json` — schema from `campaign_freeze.json` `output_schema` (primary = S1; `all_scenarios` holds S1–S3).
- `results_runs.json` — per-seed detail.
