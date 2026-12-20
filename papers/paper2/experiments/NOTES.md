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

## A+ and B+ on the slot map

`python3 plot_smarter.py` scores the same 50 S1 seeds. Figures: `figures/aplus_cash.png`, `figures/bplus_demand.png`, `figures/c_vs_smarter.png`. Counts: `pinned_runs/smarter_S1_slot.json`.

A+ keeps the real radio test and adds a static reserve: new-site build cost plus the horizon times fixed OPEX must fit in day-0 cash. Across these 50 seeds that reserve accepts the same 17,025 plans as C. Cash misses fall from 20.8% (A) to 0%.

B+ keeps the real cash update and replaces served demand with a noise-limited score: strongest server, no co-channel term, no fast fade, opening subscriber stock. A −90 dBm coverage fraction is 1.0 on every plan, because the macro blankets this grid, so that contour is not the search test. Demand misses fall from 76.0% (B) to 8.9% (B+). Those 1,501 B+ plans sit just under the 0.85 cap. A+ puts no plan outside C.

## Where a cheaper baseline is enough

`python3 regimes.py` reruns the slot twin under six parameter sets. A baseline is enough when fewer than 2% of the plans it accepts miss the true test it is standing in for, and it drops fewer than 10% of the plans C accepts. Counts: `pinned_runs/regimes_S1.json`. Figure: `figures/where_c_is_needed.png`.

With $5M on hand, A matches C. With about 10 GB per subscriber per month, or with the rate cap opened to 8 bit/s/Hz, B and B+ match C because the demand cap is slack. In the frozen city A+ matches C, while A misses cash on 22% of its plans and B misses demand on 77%. Over five years at $30 per month, A+ drops 97% of C's plans because the reserve banks the whole operating bill and ignores revenue. With a 12 kW macro and about $1.50 per month, 70% of the plans A+ accepts still go insolvent on the energy bill.
