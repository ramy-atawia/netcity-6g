# Paper 1 feasible-subset check

The 50-seed pico run is on branch `cursor/paper1-campaign50-54b5`. This folder records the feasible-seed means computed from that `results.json`.

Seed 0 is the only infeasible run. Its objective is about 20.2 and it dominates the 50-seed mean. Dropping it moves mean J to about 0.030 (A), 0.088 (B), and 0.026 (C). Relative SEM on those 49 seeds is still 9.2%, 5.9%, and 6.6%. The letter’s “within 1% of the mean” sentence is not met on either the full set or the feasible subset.

Condition B is the seeded heuristic proposer from that branch, not a language-model call. Letter TBD cells were not filled.
