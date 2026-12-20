# Paper 1 — 50-run pico campaign notes

## Scope

Extends the one-trace pilot in `../pico_s0.py` to **50 independent seeds**
under conditions **A**, **B**, and **C** on the Fu/Wang 60 GHz pico twin
(arXiv:2403.03492), reduced to one cell as in the pilot.

Letter TBD tables in `paper/letter.tex` were **not** filled.

## Twin and decisions

Reused unchanged from `pico_s0.py`:

- Path loss \(44\log_{10}(d)+43.985\) dB, Rayleigh power fades, 100 MHz,
  five powers in \([0.1,1]\) W, four spectrum quanta, two slices, four users.
- Objective \(J = 0.6\,L_{\mathrm{P95}}/L_{\mathrm{ref}} + 0.2\,E/E_{\mathrm{ref}}
  +\) loss penalty; caps \(R\ge 1\) Mb/s, \(L_{\mathrm{P95}}\le 20\) ms.
- Discrete grid size **75** (5 powers × 15 spectrum pairs).

Seeds: `0 … 49`. Exogenous fades come from `make_trace(seed)`.

## Conditions

| Code | Implementation in this run |
|------|----------------------------|
| **A** | Exhaustive high-fidelity grid (75 NDT calls). Best feasible point; if none, least-loss point. |
| **B** | **No LLM available.** Seeded heuristic proposer emits five discrete proposals (anchors near the pilot’s reasoned far-slice split, then seed-diversified far-favored grid points). High-fidelity scores only; keep best feasible else least loss. |
| **C** | Same fixed agent specification as the pilot (continuous power and far-slice share; near slice gets the remainder). SLSQP from five starts; one confirmation evaluation. |

## Metrics

For each condition, over 50 seeds:

- **mean objective** — mean of confirmed / chosen \(J\)
- **constraint-violation share** — fraction of seeds whose chosen allocation is infeasible
- **elapsed time** — wall time of that condition’s search on the seed (seconds)

**Within 1% of mean.** A metric is marked `within_1pct_of_mean` when
\(\mathrm{SEM}/|\mathrm{mean}| \le 0.01\). That matches the letter’s claim that
the displayed average of 50 runs is within 1% of the mean. In this campaign,
**no** primary metric meets that bar: a single infeasible seed (seed 0, as in
the pilot) jumps \(J\) by the loss penalty and dominates the mean / SEM.

## Summary (from `results.json`)

| Cond | Mean \(J\) | Viol. share | Mean elapsed (s) | Within 1% (obj / viol / time) | Mean NDT calls | Feasible seeds |
|------|------------|-------------|------------------|-------------------------------|----------------|----------------|
| A | 0.4332 | 0.02 | 0.00585 | no / no / no | 75.0 | 49/50 |
| B | 0.4893 | 0.02 | 0.00058 | no / no / no | 5.0 | 49/50 |
| C | 0.4287 | 0.02 | 0.15503 | no / no / no | 1290.8 | 49/50 |

## How to reproduce

```bash
cd papers/paper1/experiments/campaign50
python3 run_campaign50.py
```

Writes `results.json` in this directory. Requires `numpy` and `scipy`.

## Artifacts

| File | Role |
|------|------|
| `run_campaign50.py` | Campaign driver |
| `results.json` | Full per-seed rows plus A/B/C summaries |
| `NOTES.md` | This file |
| `README.md` | Short pointer |
