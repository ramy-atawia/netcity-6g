# Pinned twin campaign

All alternatives import `twin/`. Fidelity is a flag (`analytical` or `slot`) on the same path-loss, scheduler, EARTH energy, and cash/churn update.

```bash
cd papers/paper2/experiments
python3 run_pinned.py --scenarios S1_short_list S2_long_horizon S3_more_blocks
```

S1 took about 90 seconds for 50 seeds and three scenarios on this machine. Freeze sha256 prefix is stored in each `pinned_runs/pinned_*.json`.

Knobs that earlier branches had hardcoded (spectral-efficiency cap, demand, shadowing, rent, backhaul, \(\tilde q\), proposal budget) are fields of `campaign_freeze.json`.

Alt4 does not call a language model. It draws 64 candidates with `numpy` Generator `seed+17`.

Letter TBD cells were not edited.
