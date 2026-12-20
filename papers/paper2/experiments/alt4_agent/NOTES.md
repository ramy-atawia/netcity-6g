# Paper 2 — Alternative 4 (proposer + twin evaluate API)

## What this is

Condition A / B / C on scenario **S1_short_list** using a **proposer** that emits a fixed budget of decisions `x_t` and an analytical **TE-NDT evaluate API**:

```text
evaluate(x_t) -> {q, energy, K, M, tech_feasible, cash_feasible, jointly_feasible}
```

Code is self-contained under `alt4_agent/` (no dependency on other alternatives). Parameters come from `../campaign_freeze.json`.

## Proposer (no LLM required)

- **Mode:** deterministic heuristic ladder + seeded random well-formed proposals.
- **Proposal budget:** `PROPOSAL_BUDGET = 64` proposals per run (fixed; see `proposer.py`).
- **Reproducibility:** seed `seed_base + run_idx` with `seed_base = 20261220` from the freeze.
- **LLM:** if `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `LLM_API_KEY` / `GROQ_API_KEY` is set, the run records that a key was present but **does not call** a remote LLM (non-reproducible). Campaign results always use the heuristic/random stream.
- **Invalid proposals:** three structurally invalid templates are included each run so Condition C can count them separately (`invalid_proposal_share`).

## Twin

Light analytical stand-in consistent with the letter:

- Geometry / candidates / caps / prices / churn / rival / demand from the freeze.
- `F_tech`: NLOS-leaning path loss, Shannon rates, EARTH-style site energy, HO proxy from hysteresis/TTT.
- Cash / subscribers: revenue, OPEX, CAPEX/salvage, rival logistic churn, horizon cash path.
- Condition B selection uses fixed \(\tilde{q} = 0.90\) in place of `F_tech` for the cash map only; rate failure is scored afterward under true `evaluate`.

## Conditions

| Cond | Selection filter | Post-hoc failures |
|---|---|---|
| A | `tech_feasible` | cash failures among accepted |
| B | `cash_feasible` under \(\tilde{q}\) | rate (tech) failures among accepted |
| C | `jointly_feasible` | both failure shares ≈ 0; invalids separate |

## How to run

```bash
python3 papers/paper2/experiments/alt4_agent/run.py
# or
python3 -m alt4_agent.campaign   # from papers/paper2/experiments
```

Writes `results.json` (schema fields + `invalid_proposal_share` + diagnostics).

## S1 results (50 seeds)

See `results.json`. Headline shares (means):

- **A:** cash_fail ≈ 0.064, rate_fail = 0, accepted ≈ 0.257
- **B:** cash_fail = 0, rate_fail ≈ 0.718, accepted ≈ 0.852
- **C:** cash_fail = 0, rate_fail = 0, accepted ≈ 0.240
- **invalid_proposal_share** = 0.046875 (3/64)
- **within_1pct_band** = true (SEM of each share ≤ freeze `mean_band` 0.01)

Directionally matches H1–H3: A shows cash failures that C rejects; B shows rate failures that C rejects; C’s accepted share is below A and B.

Letter TBD tables were **not** edited.
