# SemIf prompt / context A/B report

Model: `Qwen/Qwen3-0.6B` · scenarios: 12

**Best:** `J_prod_shortlist_rich_policy_system` — 9/12 exact (0.75), top2 0.833, infeasible 0

Baseline `A_baseline`: 3/12 (0.25), infeasible 2
Lift: exact **+6**, top2 **+6**, infeasible **-2**

## Ranking

| Variant | Exact | Top-2 | Infeasible | Levers |
|---|---:|---:|---:|---|
| `J_prod_shortlist_rich_policy_system` | 9/12 | 10/12 | 0 | state=rich, q=policy, opts=shortlist, custom system |
| `H_combo_all` | 5/12 | 8/12 | 0 | state=rich, q=policy, opts=annotate, custom system |
| `B_rich_state` | 5/12 | 5/12 | 2 | state=rich, q=basic, opts=plain |
| `E_shortlist_feasible` | 4/12 | 5/12 | 0 | state=basic, q=basic, opts=shortlist |
| `A_baseline` | 3/12 | 4/12 | 2 | state=basic, q=basic, opts=plain |

## What worked

1. **Feasibility shortlist / annotate** — biggest cut in illegal spends (cash < cost).
2. **Rich state briefing** — cash, prices, AFFORDABLE/CANNOT AFFORD, wear, DOWN flags.
3. **Policy criterion** — encode buffer / service-first / no-build-when-broke rules in the question.
4. **Custom system** — optional; helps small models but forks SemIf's frozen prompt contract.

## Recommendation for NetCity coach

**Use variant J:** deterministic **shortlist** (drop unaffordable) → **rich state** briefing → **policy question** → SemIf with a **NetCity system** string (or keep default system and put the same rules in state/question if you must preserve SemIf prompt hashes).

Remaining misses on 0.6B: `wear-below-threshold` (over-eager build), `cash-critical` / `burning-cash` (prefers service over sell). A larger SemIf brain (4B) or a sell-vs-service tie-break in the shortlist should close those.

### Letter-position bias (0.6B)

SemIf maps options to `A…P`. On the same rich+annotate rows, putting the oracle-best option **last** jumped match to 9/12; natural id order stayed weak. Do **not** rely on option order — shortlist + explicit feasibility/policy text is the reliable lever.

## Best vs baseline by scenario

| Scenario | Baseline | Best | Oracle |
|---|---|---|---|
| `flight-log-insolvent-risk` | ✗ `build_small` | ✓ `wait_earn` | `wait_earn` |
| `service-when-buffer-ok` | ✓ `service_macro` | ✓ `service_macro` | `service_macro` |
| `early-expand-small` | ✓ `build_small` | ✓ `build_small` | `build_small` |
| `wear-below-threshold` | ✗ `build_small` | ✗ `build_small` | `wait` |
| `macro-already-down` | ✗ `sell_macro` | ✓ `service_macro` | `service_macro` |
| `cash-critical-cannot-service` | ✗ `build_small` | ✗ `service_small` | `sell_macro` |
| `two-worn-prioritize-worst` | ✗ `build_small` | ✓ `service_worst` | `service_worst` |
| `healthy-fleet-bank-cash` | ✓ `build_small` | ✓ `build_small` | `build_small` |
| `burning-cash-low-wear` | ✗ `service_macro` | ✗ `service_macro` | `sell_macro` |
| `dense-need-subthz` | ✗ `service_macro` | ✓ `build_small` | `build_small` |
| `buffer-edge-after-service` | ✗ `build_small` | ✓ `service_macro` | `service_macro` |
| `small-critical-macro-fine` | ✗ `build_small` | ✓ `service_small` | `service_small` |
