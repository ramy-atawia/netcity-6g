# NetCity game design

NetCity is a small management game about running a 6G operator in a growing town. Winning and losing are not coded as rules. They come out of one world model (`web/src/game/engine.ts`), and every tunable number lives in `web/src/game/params.ts`.

## How it works

The model is a system-dynamics model: **stocks** (amounts that carry over) changed by **flows** (rates), the approach behind SimCity and standard telecom subscriber models.

| Stock | Flows in | Flows out |
| --- | --- | --- |
| Cash | Taxes from people who are actually served | Licence and overhead, site upkeep, energy (rises with load), maintenance (rises with wear), building and servicing |
| People in a block | People join when our satisfaction beats the rival's quality; reputation and word of mouth from neighbouring blocks speed it up | People leave for the rival when our satisfaction is below its quality |
| Satisfaction of a block | Service people actually received this moment; slow to rise, fast to fall | Same stock, drifting down on bad service (busy-hour overload) |
| City reputation | Average happiness | Decay toward current happiness |
| Wear of a site | Time and load | Servicing |

Exogenous drivers you cannot change: rival operator quality rises over time, demand per person grows over time, and crowds happen. Breakdowns are not random events: their chance rises with wear.

## Concepts used and where they live

1. **Win and lose conditions.** Losing is emergent: cash reaches zero, or everyone switches to the rival. Success is a state of the model, shown as market share, company value and an outlook verdict. There is no scripted win target.
2. **Pressure, so that idleness loses.** The rival improves and demand grows, so standing still falls behind without any timer.
3. **Economy.** Faucets: taxes. Sinks: overhead, upkeep, energy, maintenance, building, servicing. Reinforcing loop: serve well, more people join, more income, more sites. Balancing loops: overload and wear.
4. **Traffic and demand.** A daily profile per zone (homes peak morning and evening, shops at midday, industry in working hours) with crowds as outside shocks.
5. **Choice between operators.** People pick between us and the rival with a logistic curve of the quality gap.
6. **Feedback and delay.** Satisfaction, reputation and wear have memory, so mistakes show up later and take time to repair.
7. **Player agency.** Build (three site types with different reach, capacity and cost), sell, and service. Placement matters: reach against capacity against cost.
8. **Outlook (forward projection).** The game runs the same model 20 days ahead with no further actions and reports thriving, stable, profitable but losing customers, growing but burning cash, declining, or insolvent in N days. It is derived from projected cash and people, not from thresholds.
9. **Information.** Hover details, quality bars (ours against the rival), charts of traffic, taxes and costs, and warnings in the log.
10. **Balance by search.** `web/scripts/calibrate.ts` searches the parameter space so that an idle operator fails in 20 to 35 days (roughly 8 to 14 minutes), a careless one fails fast, and a sensible one survives. Bots in `web/src/game/bots.ts` play those roles and the same checks run as tests.
11. **Determinism.** Seeded randomness only, so a game and its projection are reproducible.

## Calibration

Run `cd web && node --experimental-strip-types scripts/calibrate.ts 400 11` and copy the best parameter set into `DEFAULT_PARAMS`. Tests: `npm run test:game`.

## Feasibility

The stocks/flows model is written as a math program in `docs/feasibility.md`. Solver checks (`npm run feasibility:solver`) ask whether a cash-positive fleet and a multi-day build plan exist; `npm run feasibility` re-runs the real engine (idle fails, sensible survives) as the certificate that matters for the shipped game.

## Model correctness

Checked and fixed:

1. **Phantom demand.** Empty tiles used to load sites with a nominal population of 25. An empty town could show 50%+ site load. Demand now uses only real people.
2. **Double-counted overlap.** Two sites covering the same tile used to each count its full demand. Demand is now split evenly among covering sites, so adding capacity lowers load instead of leaving it unchanged.
3. **Outlook step size.** The 20-day outlook used 1-hour steps while the live clock uses 0.25-hour steps. It now uses the same step, so the projection matches the live model (still with random events turned off).
4. **Outlook copy.** The panel says "if you take no further actions", which includes not servicing sites.

Automated checks: empty-town load is zero; overlapping loads sum to the single-site load; idle / sensible / careless bots meet the design targets (`npm run test:game`).

## Known limits

The sensible bot is capped at 24 sites and typically holds about 15% of the market with a "profitable but losing customers" outlook once it stops investing: a human who keeps expanding and servicing can do better. Parameters are game-scale assumptions, anchored loosely to telecom figures (contract churn of about 1% a month, quality of experience driving churn) and not fitted to real data. Idle failure lands around day 18 with the current set (about 7 minutes at 24 seconds a day).
