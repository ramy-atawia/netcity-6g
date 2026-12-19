# SemIf vs NetCity oracle — optimality report

Model: `Qwen/Qwen3-0.6B` · horizon: 48h · buffer: $20,000

## Summary

- Scenarios evaluated: **12**
- Exact match with oracle: **5/12** (0.417)
- Top-2 agreement: **5/12** (0.417)
- Infeasible SemIf picks: **2**

Oracle scores mirror NetCity service/build costs, wear² outage hazard,
income-at-risk, and the sensible-bot cash buffer — not SemIf’s training data.

## Per scenario

| Scenario | Oracle | SemIf | Rank | Gap | Status |
|---|---|---|---:|---:|---|
| `flight-log-insolvent-risk` | `wait_earn` | `build_small` | 5 | 1000002000.0 | **infeasible** |
| `service-when-buffer-ok` | `service_macro` | `service_macro` | 1 | 0.0 | **match** |
| `early-expand-small` | `build_small` | `build_small` | 1 | 0.0 | **match** |
| `wear-below-threshold` | `wait` | `wait` | 1 | 0.0 | **match** |
| `macro-already-down` | `service_macro` | `wait` | 5 | 85044.1 | **miss** |
| `cash-critical-cannot-service` | `sell_macro` | `build_small` | 5 | 1000003390.0 | **infeasible** |
| `two-worn-prioritize-worst` | `service_worst` | `service_worst` | 1 | 0.0 | **match** |
| `healthy-fleet-bank-cash` | `build_small` | `service_macro` | 4 | 13939.4 | **miss** |
| `burning-cash-low-wear` | `sell_macro` | `service_macro` | 4 | 45355.7 | **miss** |
| `dense-need-subthz` | `build_small` | `service_macro` | 4 | 16099.7 | **miss** |
| `buffer-edge-after-service` | `service_macro` | `build_small` | 4 | 27444.2 | **miss** |
| `small-critical-macro-fine` | `service_small` | `service_small` | 1 | 0.0 | **match** |

## Misses & infeasible picks

### `flight-log-insolvent-risk` — Macro ~90% wear, cash << service cost (flight-log pattern)
- Oracle: `wait_earn` (score 2000.0)
- SemIf: `build_small` (p=0.6422, rank 5, gap 1000002000.0)
- Oracle ranking: `wait_earn`, `sell_macro`, `service_macro`, `service_small`, `build_small`

### `macro-already-down` — Macro is in outage; cash can afford service
- Oracle: `service_macro` (score 71400.0)
- SemIf: `wait` (p=0.9885, rank 5, gap 85044.1)
- Oracle ranking: `service_macro`, `service_small`, `build_small`, `sell_macro`, `wait`

### `cash-critical-cannot-service` — High wear but cash only covers small service
- Oracle: `sell_macro` (score 3390.0)
- SemIf: `build_small` (p=0.9659, rank 5, gap 1000003390.0)
- Oracle ranking: `sell_macro`, `wait_earn`, `service_small`, `service_macro`, `build_small`

### `healthy-fleet-bank-cash` — All sites healthy; no urgent spend
- Oracle: `build_small` (score 694.0)
- SemIf: `service_macro` (p=0.6449, rank 4, gap 13939.4)
- Oracle ranking: `build_small`, `wait`, `service_healthy`, `service_macro`

### `burning-cash-low-wear` — Net negative, wear low — stop spending
- Oracle: `sell_macro` (score 20280.0)
- SemIf: `service_macro` (p=0.8825, rank 4, gap 45355.7)
- Oracle ranking: `sell_macro`, `build_small`, `wait`, `service_macro`, `build_macro`

### `dense-need-subthz` — Healthy cash, low wear, need dense capacity
- Oracle: `build_small` (score 3070.0)
- SemIf: `service_macro` (p=0.9606, rank 4, gap 16099.7)
- Oracle ranking: `build_small`, `wait`, `build_subthz`, `service_macro`, `build_macro`

### `buffer-edge-after-service` — Service affordable but empties the $20k buffer
- Oracle: `service_macro` (score 3774.2)
- SemIf: `build_small` (p=0.5974, rank 4, gap 27444.2)
- Oracle ranking: `service_macro`, `wait_earn`, `service_small`, `build_small`

## Method notes

- **Infeasible** = action costs more cash than available (engine would refuse).
- **Match** = SemIf argmax equals oracle argmax.
- Qwen3-0.6B is SemIf’s accuracy floor; treat misses as quality limits of the small CPU model,
  not as proof the SemIf *method* is wrong for NetCity.
