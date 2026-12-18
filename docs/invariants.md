# NetCity model invariants

These checks catch **engine bugs**, not bad play. If one fails, a fuchsia **Model fault** banner appears and a `fault` row is written to the flight log.

| ID | Meaning |
| --- | --- |
| `I-cash-integral` | Over one clock step with no build/sell/service, cash changes by exactly `(income − cost) × dt` (except the broke clamp to $0). |
| `I-bounds` | Population ≥ 0; satisfaction and wear in `[0, 1]`; market share in `[0, 1]`. |
| `I-empty-load` | If nobody lives in the town, every live site’s load is 0. |
| `I-outlook-pure` | Running the 20-day outlook must not mutate the live game (checked in unit tests). |

## Expected pressure (not faults)

Harsh outcomes while invariants pass are balance/design signals — e.g. idle towns declining, nights worse than days, outages after high wear.

## Offline check

```bash
cd web
node --experimental-strip-types scripts/analyze-log.ts path/to/netcity-flight.json
```

Exits non-zero if the log contains any `fault` records.
