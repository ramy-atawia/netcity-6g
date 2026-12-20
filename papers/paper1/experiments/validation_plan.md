# Experimental validation plan

Companion to the IEEE letter draft in `paper/letter.tex`.
This plan is the only source of numbers for that letter.
Until a run finishes, every result cell stays blank.
Do not backfill the letter with illustrative digits.

The letter compares three conditions under one objective, one decision encoding, and one NDT evaluation budget:

| Code | Condition | What it is allowed to do |
|---|---|---|
| A | Exhaustive NDT evaluation | Evaluate a frozen grid, or a frozen Latin hypercube if the grid exceeds the budget. High fidelity only. No adaptation. |
| B | Language model only | Propose configurations directly. High fidelity only. No solver. No fidelity choice. |
| C | Proposed loop | Emit experiment specifications. A solver searches each one. The NDT runs at the fidelity named in the specification. |
| C-flat | Ablation | Same agent and solver as C. Fidelity locked to high. Used for hypothesis H3, not as a fourth primary column. |

Two negative controls sit outside the letter's primary table and inside this plan:

| Code | Condition | What it answers |
|---|---|---|
| R | Random specifications, same solver and fidelities as C | Did the agent do anything a random experimenter would not? |
| H | Human-written formulation, round-robin experiments, same solver | Did the agent do anything beyond handing a solver a correct formulation? |

## Shared rules

These rules are frozen before E1. Changing them after seeing a curve is a new campaign, not a revision.

**Objective.** Every method minimizes

\[
J(x) = \alpha L_{\mathrm{P95}}(x) + \beta E(x) + \gamma P_{\mathrm{loss}}(x)
\]

with \(\alpha = 0.6\), \(\beta = 0.2\), \(\gamma = 0.2\), unless an experiment below overrides the weights.
Caps, shared by every method: P95 latency \(\le 10\,\mathrm{ms}\) for the latency-critical class, packet loss \(\le 10^{-3}\), per-cell power inside a declared box, allocated bandwidth \(\le\) available bandwidth, handover rate \(\le\) a declared cap.
The box, the bandwidth pool, and the handover cap are constants of each scale, written into that scale's scenario file, not chosen per method.

**Decision encoding.** One vector for every method.
Slow coordinates are present even for a fast question, and the method may leave them at the baseline.
A and B and C-flat score a candidate by a high-fidelity run.
C may score a coordinate on a cheaper model and promote survivors.

**Confirmation.** Every method closes by spending budget on one high-fidelity confirmation of its recommended vector.
The leaderboard value is that confirmation.
A method that cannot afford confirmation has no feasible recommendation.
A win that exists only on a surrogate does not count.

**Budget.** Normalized cost \(C(\mathcal{E}) = w(\phi)\,\tau(\mathcal{T})\).
The weights \(w\) and durations \(\tau\) come from E0 and are then frozen.
Report elapsed time beside normalized cost.
The primary axis is normalized cost.

**Seeds.** Exogenous traces (mobility, traffic, the single cell failure) are frozen per seed.
Seed counts: S0 = 20, S1 = 10, S2 = 5, S3 = 3.
Report the median and the interquartile range across seeds.
A hypothesis is supported only when the predeclared intervals separate in the direction claimed.
Overlap is reported as no gain.

**Gains, defined once.**

| Gain | Definition | Supports |
|---|---|---|
| Cost ratio to target | \(B_{\delta}(A) / B_{\delta}(C)\) | H1, when \(> 1\) |
| Violation reduction | final-violation rate of B minus final-violation rate of C | H2, when \(> 0\) |
| Horizon leverage | cost of C-flat divided by cost of C, at a fixed confirmation gap | H3, when \(> 1\) |
| Confirmation regret | confirmed \(J\) minus \(J^{\star}\) | All, on S0 where \(J^{\star}\) exists |

\(\delta \in \{0.10, 0.05, 0.01\}\).
\(J^{\star}\) is the best feasible high-fidelity objective on the exhaustive S0 grid.
It is not computed on S1–S3.

## Models

Three fidelities, one city, shared state.

| Fidelity | What it resolves | Used for |
|---|---|---|
| High | SINR, association, handover events, queueing delay over the horizon \(\mathcal{T}\) | Search for A, B, and C-flat. Confirmation for every method. |
| Medium | Load, interference temperature, compute queues. No per-packet scheduler. | Spectrum, migration, day-scale configuration inside C. |
| Surrogate | Capacity, coverage probability, CAPEX and OPEX. No packets. | Month-scale and year-scale coordinates inside C. |

S0 and S1 can use an analytical high-fidelity stand-in (geometry-based SINR plus a queueing delay) so the letter's first numbers do not wait on a packet simulator.
S2 should repeat the S1 ranking on a network simulator (5G-LENA or an equivalent) for the fast decisions, as a fidelity check of the stand-in.
S3 is budget-capped and does not claim optimality.
A disagreement between the analytical stand-in and the network simulator on S1 is reported.
It does not get to rewrite S0 after the fact.

Optimizer class by horizon, as in the letter:

| Horizon | Class |
|---|---|
| 100 ms – 10 s | Model-predictive control or a small nonlinear program |
| 1 min – 24 h | Stochastic program or MILP |
| 1 – 7 days | Robust optimization on a scenario set |
| 6 months – 5 years | Mixed-integer planning on the surrogate |

The acquisition rule inside a specification, for every experiment unless noted, is expected improvement on \(J\) subject to the remaining budget, with infeasible points scored by total violation magnitude.
The agent chooses the specification.
Expected improvement only ranks points inside it.

## Scales

| Scale | Cells | Users | Role |
|---|---:|---:|---|
| S0 | 3 | 30 | Exhaustive grid. Supplies \(J^{\star}\). |
| S1 | 7 | 100 | First scale where the grid no longer fits a small budget. |
| S2 | 19 | 500 | Check that S1 rankings survive a network simulator. |
| S3 | 100 | 10,000 | Budget-capped only. No exhaustive reference. |

Geometry, path loss, and the traffic trace are scenario files checked into the campaign, one per scale.
Methods do not receive a different map.

## Decision catalog

| ID | Decision | Horizon | Coordinates | Fidelity under C | Constraints that bind |
|---|---|---|---|---|---|
| D1 | Handover margins | 10 s | Hysteresis, time-to-trigger, A3 offset on each border | High | Handover rate, radio-link failure, P95 latency |
| D2 | Power and association | 1 s | Per-cell power, user association | High | Power box, bandwidth |
| D3 | Scheduler weights | 1 s | Per-slice weights | High | Slice latency and loss caps |
| D4 | Service migration | 30 min | VNF placement, path | Medium, then confirmation | CPU, migration cost, latency |
| D5 | Spectrum shares | 24 h | Bandwidth per cell per slice | Medium, then confirmation | Pool, interference temperature |
| D6 | Cell configuration | 7 days | Electrical tilt, cell on/off, neighbor list | Medium, then confirmation | Coverage, energy |
| D7 | Compute at base station | 6 months | Server count and site, among candidates | Surrogate, then confirmation | CAPEX, forecast P95 |
| D8 | Site deployment | 5 years | Subset of candidate sites | Surrogate, then confirmation | Budget, coverage probability |

Fast questions leave D7 and D8 at baseline unless the agent spends budget to move them.
That spend is visible in the ledger.

## Reading rules, copied from the letter

- **H1.** On S0, supported only if the median \(B_{0.05}(C)\) is below the median \(B_{0.05}(A)\) and the interquartile ranges do not overlap.
- **H2.** Supported only if, at every budget in the grid, C's median final-recommendation violation rate is below B's and C's median confirmed feasible \(J\) is better.
- **H3.** Supported only if the median C-flat/C cost ratio exceeds 1 at the 6-month and 5-year horizons and the confirmation gap stays inside \(\delta = 0.05\).

If a rule fails, the letter says so in that cell.
It does not switch the metric.

## Experiments

Run in this order.
E0 and E10 do not rank methods.
E1 is the first ranking and the first figure of the letter.

### E0 — Calibrate cost weights

Measure elapsed time of high, medium, and surrogate evaluations on S0 and S1, 30 repeats, decisions D2 and D5.
Set \(w(\phi)\) proportional to median elapsed time, normalized so the high-fidelity weight is 1.
Set \(\tau(\mathcal{T})\) proportional to simulated horizon, normalized so a 10 s high-fidelity run has \(\tau = 1\).
Freeze both tables in the scenario manifest.
No method is scored in E0.

| Fidelity | Median elapsed time, S0 | Median elapsed time, S1 | Frozen \(w\) |
|---|---|---|---|
| High | TBD | TBD | 1 by definition |
| Medium | TBD | TBD | TBD |
| Surrogate | TBD | TBD | TBD |

### E1 — Ground-truth efficiency on S0

**Question.** How much budget does C need to land within 10%, 5%, and 1% of the exhaustive feasible optimum, relative to A and B?

**Setup.** Joint D1–D3. Grid is the Cartesian product of five levels per continuous coordinate after discretization, small enough to exhaust.
Budgets at 5%, 10%, 25%, 50%, and 100% of the exhaustive high-fidelity cost.
Methods A, B, C.
This fills letter Table I and Fig. 1 on S0, and the S0 half of H2.

| Method | \(B_{0.10}\) | \(B_{0.05}\) | \(B_{0.01}\) | Confirmed \(J\) at full budget | Final violation rate |
|---|---|---|---|---|---|
| A | TBD | TBD | TBD | TBD | TBD |
| B | TBD | TBD | TBD | TBD | TBD |
| C | TBD | TBD | TBD | TBD | TBD |

**Gain to quote if H1 holds.** Median \(B_{0.05}(A) / B_{0.05}(C)\).

### E2 — Reliability against direct proposals

**Question.** When power, handover, and spectrum interact, do solver-backed specifications violate fewer constraints than direct language-model proposals at the same cost?

**Setup.** S0 and S1. Decisions D1, D2, D5 together, so a handover margin that looks locally safe can break the latency cap once spectrum moves.
Budgets: five log-spaced values from one confirmation run up to the S1 Latin-hypercube cap used by A.
Methods A, B, C.
Invalid B proposals count as violations and as spent evaluations.
Invalid C specifications count in the formulation-failure column and spend no NDT budget.

| Scale | Method | Proposal violation | Final violation | Formulation failure | Confirmed feasible \(J\) |
|---|---|---|---|---|---|
| S0 | B | TBD | TBD | n/a | TBD |
| S0 | C | TBD | TBD | TBD | TBD |
| S1 | B | TBD | TBD | n/a | TBD |
| S1 | C | TBD | TBD | TBD | TBD |

**Gain to quote if H2 holds.** Final-violation rate of B minus final-violation rate of C, at the middle budget, separately on S0 and S1.

### E3 — Budget curves past the exhaustive grid

**Question.** On S1 and S2, where A cannot finish the grid, does C's confirmed-objective curve dominate A's at equal normalized cost?

**Setup.** Joint D1, D2, D4, D5.
A spends the budget on a Latin hypercube, seed frozen in the manifest.
Same budget grid for B and C.
S2 repeats the fast coordinates on a network simulator.
If the S2 ranking of methods disagrees with S1, both curves go in the letter and the analytical stand-in is demoted to a development tool.

| Scale | Budget fraction | Confirmed \(J\), A | Confirmed \(J\), B | Confirmed \(J\), C |
|---|---|---|---|---|
| S1 | 0.05 | TBD | TBD | TBD |
| S1 | 0.10 | TBD | TBD | TBD |
| S1 | 0.25 | TBD | TBD | TBD |
| S1 | 0.50 | TBD | TBD | TBD |
| S2 | 0.05 | TBD | TBD | TBD |
| S2 | 0.10 | TBD | TBD | TBD |
| S2 | 0.25 | TBD | TBD | TBD |

This figure is the primary plot of the letter once E1 has anchored \(J^{\star}\).

### E4 — One horizon at a time

**Question.** Does choosing fidelity reduce cost as the horizon lengthens, at a fixed confirmation gap of 5% relative to the best confirmed objective found by C-flat at the largest budget?

**Setup.** S1. One decision family per row: D1, D4, D5, D7, D8.
Methods C and C-flat.
The quality target is defined on the high-fidelity confirmation, including for D7 and D8, whose confirmation is a busy-hour high-fidelity run on the topology the slow decision produced.
C-flat pays high-fidelity cost during search.
C may search on the catalog fidelity and must still pay for confirmation.

| Decision | Horizon | Cost, C | Cost, C-flat | Ratio C-flat / C | Confirmation gap |
|---|---|---|---|---|---|
| D1 | 10 s | TBD | TBD | TBD | TBD |
| D4 | 30 min | TBD | TBD | TBD | TBD |
| D5 | 24 h | TBD | TBD | TBD | TBD |
| D7 | 6 months | TBD | TBD | TBD | TBD |
| D8 | 5 years | TBD | TBD | TBD | TBD |

**Gain to quote if H3 holds.** The two slowest ratios.
A ratio near 1 on D7 and D8 means the hierarchy did not pay for itself.
That result is reportable.

### E5 — Downtown cascade

**Question.** Given one verbal objective and a budget that can buy any of D1–D8, which experiments does C purchase, and does that mix beat spending the same budget entirely at high fidelity?

**Scenario.** Morning demand ramp in the central cluster of S1, then S2.
Latency-critical class is vehicle traffic through the cluster.
The shared vector includes D1–D8.
Methods A, B, C, C-flat.
A, B, and C-flat score every search candidate with a high-fidelity busy-hour window of 10 minutes.
C may use the catalog fidelity per coordinate.
All four pay for one confirmation: a high-fidelity busy hour on the full recommended vector.

Record, for C only, the fraction of budget spent at each fidelity and on each decision family.
That breakdown is the mechanistic evidence behind H3.
The leaderboard is still confirmed \(J\) and final violation rate.

| Scale | Method | Confirmed \(J\) | Final violation | Budget share, high | Budget share, medium | Budget share, surrogate |
|---|---|---|---|---|---|---|
| S1 | A | TBD | TBD | 1 | 0 | 0 |
| S1 | B | TBD | TBD | 1 | 0 | 0 |
| S1 | C-flat | TBD | TBD | 1 | 0 | 0 |
| S1 | C | TBD | TBD | TBD | TBD | TBD |
| S2 | C-flat | TBD | TBD | 1 | 0 | 0 |
| S2 | C | TBD | TBD | TBD | TBD | TBD |

### E6 — Is the middle fidelity doing work?

**Question.** On spectrum allocation, does banning the medium model, or banning the surrogate, change confirmed \(J\) at fixed cost?

**Setup.** S1, decision D5, three variants of C: all fidelities, medium banned, surrogate banned.
C-flat is the high-only point.
Same budget as the middle point of E3.

| Variant | Confirmed \(J\) | Cost to \(\delta = 0.05\) | Final violation |
|---|---|---|---|
| All fidelities | TBD | TBD | TBD |
| Medium banned | TBD | TBD | TBD |
| Surrogate banned | TBD | TBD | TBD |
| C-flat | TBD | TBD | TBD |

If "medium banned" matches "all fidelities," the letter should not claim three fidelities.
It should claim the fidelities that moved the curve.

### E7 — Uncertainty, robust versus deterministic search

**Question.** As rate forecasts degrade, does a robust or scenario formulation inside C hold the loss cap on held-out traces better than a deterministic formulation?

**Setup.** S0 and S1, decision D5.
Forecast noise at three levels: none, moderate, heavy, with the noise law written in the manifest before the run.
Inside C only: deterministic solver versus scenario solver.
Score on a held-out trace set that neither formulation sees.
This experiment connects the loop to robust predictive allocation.
It is not one of H1–H3.
It does not reuse numerical claims from earlier papers.

| Scale | Noise | Outage rate, deterministic | Outage rate, scenario | Confirmed \(J\), deterministic | Confirmed \(J\), scenario |
|---|---|---|---|---|---|
| S0 | none | TBD | TBD | TBD | TBD |
| S0 | moderate | TBD | TBD | TBD | TBD |
| S0 | heavy | TBD | TBD | TBD | TBD |
| S1 | none | TBD | TBD | TBD | TBD |
| S1 | moderate | TBD | TBD | TBD | TBD |
| S1 | heavy | TBD | TBD | TBD | TBD |

### E8 — Cell failure fork

**Question.** After one cell fails at a declared minute, which recovery branch does the agent test, and what confirmed P95 latency does the recommended policy achieve in the next 60 s?

**Setup.** S1. The failure time and the failed cell are in the scenario file.
Allowed branches, all in the shared encoding: secondary-cell reassignment, spectrum move (D5 restricted to the affected cluster), admission tightening, service migration (D4).
Methods A, B, C.
Budget equals 30 high-fidelity minutes of search plus confirmation.
Ledger must show which branches were actually simulated.

| Method | Branches evaluated | Confirmed P95 in the next 60 s | Final violation | Cost |
|---|---|---|---|---|
| A | TBD | TBD | TBD | TBD |
| B | TBD | TBD | TBD | TBD |
| C | TBD | TBD | TBD | TBD |

### E9 — Latency–energy tradeoff

**Question.** At fixed budget, how much of the confirmed Pareto front does each method recover as \(\alpha\) and \(\beta\) move?

**Setup.** S1, decisions D1–D2.
Five weight pairs with \(\alpha + \beta = 0.8\), \(\gamma = 0.2\): \(\alpha \in \{0.2, 0.4, 0.6, 0.7, 0.75\}\).
Methods A, B, C.
Metric is the hypervolume of confirmed feasible points against a reference point fixed in the manifest.

| \(\alpha\) | Hypervolume A | Hypervolume B | Hypervolume C |
|---|---|---|---|
| 0.20 | TBD | TBD | TBD |
| 0.40 | TBD | TBD | TBD |
| 0.60 | TBD | TBD | TBD |
| 0.70 | TBD | TBD | TBD |
| 0.75 | TBD | TBD | TBD |

### E10 — Formulation audit

**Question.** How often does the emitted specification contain the variables and constraints the objective named?

**Setup.** Thirty objectives, ten of them listed below, twenty more written in the same form before any model call and checked in with the manifest.
A human marks each specification valid or invalid before any solve.
No NDT evaluation is run.
Validity requires: every named cap appears as a constraint, every named tunable appears as a variable or is explicitly frozen, and the objective matches the named weights.
This audit caps H2.
Solver credit is not claimed on invalid specifications.

The first ten objectives:

1. Hold vehicle P95 latency under 10 ms and minimize energy. Tunables: power, association.
2. Cut handover rate in half without raising packet loss. Tunables: hysteresis, time-to-trigger.
3. Reallocate spectrum for the evening peak under a forecast the prompt calls uncertain. Tunables: per-cell bandwidth.
4. Migrate the video function off an overloaded base station compute. Tunables: placement. Cap: CPU and latency.
5. Turn two cells off overnight if coverage stays above the stated probability.
6. Place one new server at the base station for the next six months under a capital cap.
7. Choose three new sites out of a candidate list under a five-year budget.
8. Meet a slice latency cap and a slice loss cap at once. Tunables: scheduler weights and spectrum.
9. Recover from a named cell failure in 60 s. Tunables: reassociation and admission.
10. Minimize energy subject to the latency cap, and ignore any configuration that raises handover rate above the cap.

| Batch | Specifications | Valid | Missing constraint | Extra variable | Wrong objective |
|---|---:|---:|---:|---:|---:|
| First 10 | 10 | TBD | TBD | TBD | TBD |
| Full 30 | 30 | TBD | TBD | TBD | TBD |

If validity on the full set is below 80%, the letter states that limit next to any H2 claim.

### E11 — Scale sweep at one budget

**Question.** At one frozen normalized budget, how do elapsed time, solver effort, NDT evaluations, and confirmation regret grow from S0 to S3?

**Setup.** Joint D1, D2, D4, D5.
Budget equals the S0 cost of \(B_{0.05}(C)\) from E1, rescaled only by the E0 weight of a high-fidelity call so the normalized budget matches across scales.
Methods A, B, C.
S3 has no \(J^{\star}\); report confirmed \(J\) only.

| Scale | Method | Elapsed time | Solver search-tree size | High-fidelity NDT evaluations | Confirmed \(J\) |
|---|---|---|---|---|---|
| S0 | A | TBD | n/a | TBD | TBD |
| S0 | B | TBD | n/a | TBD | TBD |
| S0 | C | TBD | TBD | TBD | TBD |
| S1 | C | TBD | TBD | TBD | TBD |
| S2 | C | TBD | TBD | TBD | TBD |
| S3 | A | TBD | n/a | TBD | TBD |
| S3 | B | TBD | n/a | TBD | TBD |
| S3 | C | TBD | TBD | TBD | TBD |

S3 is a stress report.
It is not an optimality claim.

### E12 — Negative controls

**Question.** Does C beat a random experimenter with the same solver, and a human formulation with no agent?

**Setup.** Repeat E1 on S0 and the middle budget of E3 on S1.
Add conditions R and H.
H uses the formulation a human writes from objective 1 in E10, then spends the budget on round-robin evaluation of the solver's candidate list.
R samples specifications uniformly from the catalog of fidelities and decision families, then calls the same solver.

| Scale | C | R | H | A |
|---|---|---|---|---|
| S0 confirmed \(J\) | TBD | TBD | TBD | TBD |
| S0 cost to \(\delta = 0.05\) | TBD | TBD | TBD | TBD |
| S1 confirmed \(J\) | TBD | TBD | TBD | TBD |

If R matches C, the letter does not claim agentic selection.
If H matches C, the letter claims the formulation-plus-solver split and does not claim adaptive experiment choice.

## What gets copied into the letter

| Letter slot | Filled by | Only if |
|---|---|---|
| Fig. 1, budget curves | E1 on S0, E3 on S1 | E0 weights are frozen |
| Table I, \(B_{\delta}\) | E1 | The S0 grid was actually exhausted |
| Fig. 2 and Table II, violations | E2 | Final and proposal violations were logged separately |
| Fig. 3 and Table III, horizons | E4 | Confirmation was charged |
| Prose on formulation risk | E10 | The 30 objectives were frozen beforehand |
| Any sentence about the agent itself | E12 | R and H were run |

E5–E9 and E11 stay in this plan until the letter has room.
They are the appendix campaign, not silent deletions.

## Recommended first week of runs

1. Freeze scenario files for S0 and S1, including the failure cell, the weight vector, and the thirty E10 prompts.
2. Run E0. Commit the weight table.
3. Run E10. If validity is weak, fix the schema, not the prompts, and rerun E10 before any NDT comparison.
4. Exhaust S0. Record \(J^{\star}\). Run E1.
5. Run E2 on S0.
6. Stop and fill the letter tables that those runs support.
7. Only then build the medium and surrogate models required by E4.

The first honest figure is E1: confirmed objective against budget on a problem small enough that exhaustive search can finish.
