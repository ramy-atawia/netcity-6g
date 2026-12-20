# Pinned campaign comparison

One twin (`experiments/twin/`) scores every alternative. Freeze `campaign_freeze.json`, id `paper2-te-ndt-abc-v2-pinned`, sha256 prefix `e858f3989d54`. 50 seeds from `20261220`. 1536 candidates (build subset × power × spectrum). Letter TBD cells are not filled. No row is citable under the letter’s “within 1% of the mean” rule: `within_1pct_band` is false for every alternative.

Conditional means (q, cash, energy, subscribers, fail shares) skip seeds that accepted nobody. `accepted_share` still averages all 50 seeds. Slot-fail is 0 on this freeze: the 1 Mb/s latency test does not bind once spectral efficiency is capped at 2 bit/s/Hz.

## S1

| Alt | Cond | Cash fail | Rate fail | Accepted | Mean q | End cash | Energy (J) | Subscribers | Slot fail | Seeds |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Alt1 analytical | A | 0.283 | 0.000 | 0.317 | 0.920 | 17059 | 3.935e8 | 954.3 | 0 | 50 |
| Alt1 | B | 0.000 | 0.728 | 0.938 | 0.771 | 77469 | 3.688e8 | 701.8 | 0 | 50 |
| Alt1 | C | 0.000 | 0.000 | 0.255 | 0.899 | 29375 | 3.885e8 | 912.4 | 0 | 46 |
| Alt3 slot | A / C-flat | 0.357 | 0.000 | 0.280 | 0.905 | 19438 | 3.963e8 | 927.0 | 0 | 50 |
| Alt3 | B | 0.000 | 0.764 | 0.938 | 0.767 | 77468 | 3.688e8 | 698.6 | 0 | 50 |
| Alt3 | C | 0.000 | 0.000 | 0.222 | 0.891 | 37469 | 3.917e8 | 898.5 | 0 | 48 |
| Alt4 heuristic, budget 64 | A | 0.365 | 0.000 | 0.277 | 0.905 | 18853 | 3.947e8 | 928.0 | 0 | 49 |
| Alt4 | B | 0.000 | 0.769 | 0.933 | 0.767 | 77497 | 3.708e8 | 697.9 | 0 | 50 |
| Alt4 | C | 0.000 | 0.000 | 0.214 | 0.894 | 37018 | 3.979e8 | 904.9 | 0 | 44 |
| Alt5 search analytical, metrics on slot | A | 0.283 | 0.298 | 0.317 | 0.887 | 17044 | 3.935e8 | 891.5 | 0 | 50 |
| Alt5 | B | 0.000 | 0.764 | 0.938 | 0.767 | 77468 | 3.688e8 | 698.6 | 0 | 50 |
| Alt5 | C | 0.000 | 0.394 | 0.255 | 0.870 | 29361 | 3.885e8 | 856.6 | 0 | 46 |

Alt5 confirm-flip share: A 0.556, B 0.764, C 0.394.

### Hypotheses (S1)

| Alt | H1 | H2 | H3 |
|---|---|---|---|
| Alt1 | Pass. A cash-fail 0.283, C cash-fail 0 | Pass. B rate-fail 0.728, C rate-fail 0 | Pass. C accepted 0.255 is below A 0.317 and below B 0.938 |
| Alt3 | Pass. A cash-fail 0.357, C 0 | Pass. B rate-fail 0.764, C 0 | Pass. C 0.222 < A 0.280 and < B 0.938 |
| Alt4 | Pass, same direction | Pass | Pass. C 0.214 < A 0.277 and < B 0.933 |
| Alt5 | Pass on cash | Fail. C rate-fail 0.394 on the confirm map | Search accept share still has C below A and B. Confirmed plans do not |

C-flat on the slot map is identical to Alt3 A. The cash constraint is the only difference between C and C-flat.

Paired over the 48 S1 seeds where both A and C accepted at least one plan (Alt3): C minus A is Δq = −0.014, Δ end cash = +16419, Δ energy = −4.02e6 J, Δ subscribers = −29.5. C minus B is Δq = +0.120, Δ end cash = −40001, Δ subscribers = +195. Coupling drops the cash-failing builds that A keeps, and it drops the radio-failing builds that B keeps. End cash of C sits between A and B.

## S2 (30 days, slot map)

Alt3 A cash-fail 0.627, end cash −14216. Alt3 C cash-fail 0, end cash +17708, accepted 0.131 versus A 0.248 and B 0.820. B rate-fail 0.841, C rate-fail 0. H1–H3 hold. The 1% band does not.

## S3 (16 blocks)

Only 2 of 50 seeds accept any technical plan. Do not cite.

## What this run is

Alt1 and Alt3 agree on the direction of H1–H3. Alt4, a seeded heuristic over 64 candidates of the same grid, agrees. Alt5 does not survive confirmation: plans the analytical map calls jointly feasible still miss the rate cap on the slot map 39% of the time.

## What this run is not

- Not a SUMO or O-RAN near-real-time confirmation.
- Not an LLM proposer. Alt4 records `invalid_proposal_share = 0` because every draw is on the frozen grid.
- Not inside the letter’s 1% band. Relative SEM on accepted share and end cash is several percent.
- Not a filled TBD table.

Full numbers: `pinned_runs/pinned_<scenario>.json`. Per-seed rows: `pinned_runs/pinned_<scenario>_seeds.json`.
