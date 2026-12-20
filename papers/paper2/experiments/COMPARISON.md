# Paper 2 campaign comparison (Review)

**Branch:** `cursor/campaign-review-54b5`  
**Sources (git show only; numbers not invented):**

| Alt | Branch | `results.json` | `NOTES.md` |
|---|---|---|---|
| Alt1 | `origin/cursor/paper2-alt1-analytical-54b5` | `papers/paper2/experiments/alt1_analytical/results.json` | same dir |
| Alt3 | `origin/cursor/paper2-alt3-wrapper-54b5` | `papers/paper2/experiments/alt3_wrapper/results.json` | same dir |
| Alt4 | `origin/cursor/paper2-alt4-agent-54b5` | `papers/paper2/experiments/alt4_agent/results.json` | same dir |
| Alt5 | `origin/cursor/paper2-alt5-couple-54b5` | `papers/paper2/experiments/alt5_couple/results.json` | same dir |
| Paper 1 | `origin/cursor/paper1-campaign50-54b5` | `papers/paper1/experiments/campaign50/results.json` | same dir |

**Hypothesis rules** (from `papers/paper2/paper/letter.tex`, not TBD cells):

- **H1:** A’s `cash_fail_share` exceeds the freeze `mean_band` (0.01) while C’s cash-fail share is zero on returned plans.
- **H2:** B’s `rate_fail_share` exceeds 0.01 while C’s rate-fail share is zero on returned plans.
- **H3:** C’s `accepted_share` lies below A’s and below B’s by more than 0.01; a smaller gap is “no gain from the coupling.”

Letter claim also requires averages of 50 runs **within 1% of the displayed mean** (`within_1pct_band` / relative SEM). That is scored separately from H1–H3 direction.

This memo does **not** fill letter TBD tables.

---

## 1. Summary table — S1 (`S1_short_list`, `n_runs=50`)

Values copied from each alt’s `results.json` `conditions` block (primary S1).

| Alt | Cond | cash_fail | rate_fail | accepted | within_1pct_band |
|---|---|---:|---:|---:|:---:|
| **Alt1** | A | 0.96 | 0.0 | 0.556927 | false |
| Alt1 | B | 0.0 | 1.0 | 0.96875 | false |
| Alt1 | C | 0.0 | 0.0 | 0.526042 | false |
| **Alt3** | A | 0.014461538461538463 | 0.0 | 0.25235897435897436 | true |
| Alt3 | B | 0.0 | 0.7467179487179487 | 0.9846153846153847 | true |
| Alt3 | C | 0.0 | 0.0 | 0.2378974358974359 | true |
| **Alt4** | A | 0.064147 | 0.0 | 0.256721 | true |
| Alt4 | B | 0.0 | 0.718077 | 0.852459 | true |
| Alt4 | C | 0.0 | 0.0 | 0.240328 | true |
| **Alt5** | A | 1.0 | 1.0 | 0.0 | false |
| Alt5 | B | 0.0 | 0.98 | 0.02 | false |
| Alt5 | C | 0.0 | 0.12 | 0.88 | false |

**Alt5 extras** (same `results.json`): `confirm_flip_share = 0.04`; by condition A/B/C = `0.0` / `0.0` / `0.12`.  
**Alt4 extras:** `invalid_proposal_share = 0.046875`; proposer mode in `notes`: `heuristic_random`; budget 64/run.

### Alt1 other scenarios (same file `all_scenarios`; not letter-primary)

| Scenario | A cash / rate / acc | B cash / rate / acc | C cash / rate / acc | within_1pct |
|---|---|---|---|:---:|
| S2_long_horizon | 0.54 / 0.0 / 0.592601 | 0.0 / 1.0 / 0.984848 | 0.0 / 0.0 / 0.577828 | false |
| S3_more_blocks | 1.0 / 0.0 / 0.011212 | 0.0 / 1.0 / 0.984848 | 0.0 / 0.0 / 0.005859 | true |

---

## 2. Hypothesis check (strict letter wording)

| Alt | H1 (A cash fail ≫ C=0) | H2 (B rate fail ≫ C=0) | H3 (C accepted ≪ A and ≪ B by >0.01) | Notes |
|---|---|---|---|---|
| **Alt1** | **PASS** — A cash_fail `0.96`, C `0.0` | **PASS** — B rate_fail `1.0`, C `0.0` | **PASS** — C `0.526042` vs A `0.556927` (gap `0.030885`) and vs B `0.96875` | Direction OK; `within_1pct_band=false` (jackknife accepted max dev `0.0186` on A per `notes`) |
| **Alt3** | **PASS** — A cash_fail `0.01446…` (>0.01), C `0.0` | **PASS** — B rate_fail `0.7467…`, C `0.0` | **PASS** — C `0.2379…` vs A `0.2524…` (gap `≈0.01446`) and vs B `0.9846…` | H1 and H3 A−C gaps are barely above the 0.01 band |
| **Alt4** | **PASS** — A cash_fail `0.064147`, C `0.0` | **PASS** — B rate_fail `0.718077`, C `0.0` | **PASS** — C `0.240328` vs A `0.256721` (gap `0.016393`) and vs B `0.852459` | Heuristic proposer, not LLM (`NOTES.md`) |
| **Alt5** | **PASS** — A cash_fail `1.0`, C cash_fail `0.0` | **FAIL** — B rate_fail `0.98`, but C rate_fail `0.12` ≠ 0 | **FAIL (inverted)** — C accepted `0.88` **>** A `0.0` and **>** B `0.02` | Known anomaly: C accepted ≫ A; confirm flips on C (`0.12`) |

**Flag — Alt5:** C `accepted_share` (`0.88`) exceeds A (`0.0`) and B (`0.02`). That is the opposite of H3 and of the letter’s reason to couple the models.

---

## 3. Cross-alt consistency

### Direction (who agrees)

| Claim | Alt1 | Alt3 | Alt4 | Alt5 |
|---|---|---|---|---|
| A shows material cash failure; C does not (cash) | yes | yes (weak) | yes | yes |
| B shows material rate failure; C rate_fail = 0 | yes | yes | yes | **no** (C rate_fail `0.12`) |
| C accepted < A and < B (H3) | yes | yes | yes | **no** (inverted) |
| `within_1pct_band` true | no | yes | yes | no |

**Agreeing cluster for letter-shaped H1–H3:** Alt1, Alt3, Alt4.  
**Outlier:** Alt5 (protocol is confirm-on-high of search-on-low; metrics are high-fidelity post-checks, not the same “accept under one twin” definition as Alt1/3/4).

### Magnitudes (where they diverge)

| Metric (S1) | Alt1 | Alt3 | Alt4 | Alt5 |
|---|---:|---:|---:|---:|
| A cash_fail | **0.96** | **0.01446…** | **0.064147** | **1.0** |
| B rate_fail | **1.0** | **0.7467…** | **0.718077** | **0.98** |
| A accepted | **0.556927** | **0.2524…** | **0.256721** | **0.0** |
| B accepted | **0.96875** | **0.9846…** | **0.852459** | **0.02** |
| C accepted | **0.526042** | **0.2379…** | **0.240328** | **0.88** |

- Alt3 and Alt4 track each other closely on A/C accepted (~0.25 / ~0.24) and on B rate_fail (~0.72–0.75).
- Alt1 is the same *story* but a different *scale*: A cash_fail near 1, A/C accepted ~0.53–0.56, B accepted near 1 with rate_fail 1.0.
- Alt5 collapses A/B acceptance on the confirm twin (`0.0` / `0.02`) and inflates C acceptance (`0.88`) — not comparable as a drop-in table row next to Alt1/3/4.

Independent twin implementations (each alt’s `NOTES.md`) plus parameter retuning (busy-hour UE fraction, peak-to-average, \(\tilde q\), candidate enumeration) explain magnitude scatter even under a shared `campaign_freeze.json`.

---

## 4. Limitations / risks (harsh)

1. **Fidelity vs letter standards stack (Table `tab:std` / Alt2).**  
   Letter sources include TR 38.901, EARTH, O-RAN control split, and **SUMO** road traffic. No completed campaign is Alt2. Alt3 and Alt5 explicitly omit SUMO and full O-RAN timing/MAC; Alt5 `NOTES.md` lists static busy-hour UE samples, statistical LOS (not mesh ray tracing), equal-share scheduler, fixed other-cell activity. Reporting any of these digits as “standards confirmation” would overclaim.

2. **Shared freeze ≠ shared twin.**  
   Freeze pins caps/prices/geometry/seeds; each alt reimplements \(F_{\mathrm{tech}}\) and cash. Alt1 busy-hour stand-in (~3.3% of population), Alt3 `PEAK_TO_AVG = 3.5`, Alt4 \(\tilde q = 0.9\), Alt5 dual maps — none of these are freeze fields. Cross-alt “replication” is directional only; magnitudes are not interchangeable without a single twin binary.

3. **Alt4 heuristic proposer ≠ LLM agent.**  
   `results.json` `notes`: `mode=heuristic_random`. `NOTES.md`: API keys, if present, are recorded but **not** called; campaign always uses the heuristic/random stream. Letter contribution (2) and Table `tab:simalt` Alt4 (“LLM agent + twin API”) are not evidenced by these numbers. `invalid_proposal_share = 0.046875` is structural template noise, not model error.

4. **Alt5 confirm-flip / inverted H3.**  
   High-fidelity post-check yields C accepted `0.88` > A `0.0` and > B `0.02`. C still shows `rate_fail_share = 0.12` and `confirm_flip_share_by_condition.C = 0.12`. Under the letter’s H2/H3 wording, Alt5 **fails** and cannot populate `tab:fail` as the “proposed couple” without rewriting the claim or fixing the couple.

5. **Paper 1 within_1pct failures / seed-0 dominance.**  
   From `campaign50/results.json`: every primary metric has `within_1pct_of_mean: false` for A/B/C. Seed 0 is the sole `constraint_violation: true` run; its objective is ~`20.17` vs means ~`0.43` / `0.49` / `0.43`. Dropping seed 0, mean \(J\) falls to ~`0.030` / `0.088` / `0.026` (computed from the same `runs[]` array — for diagnosis only). Letter language that “50 runs lie within 1% of the displayed mean” is **false** for Paper 1 as run.

6. **1% band failures on Paper 2 alts meant for citation.**  
   Alt1 S1/S2 and Alt5 set `within_1pct_band: false`. Letter §eval and conclusion assert the 1% property before plotting is skipped. Filling TBD from Alt1 or Alt5 would contradict that sentence unless the band claim is softened or more seeds / a stabler estimator is used.

7. **H1/H3 are fragile on Alt3.**  
   A cash_fail `≈0.0145` and A−C accepted gap `≈0.0145` clear `mean_band=0.01` by a thin margin. A small protocol or seed-set change could flip “H1/H3 hold” to “no gain / no cash story.”

8. **Condition semantics differ on Alt5.**  
   Alt1/3/4: fail shares are among plans accepted under that condition’s filter on one twin. Alt5: search on low, metrics on high — so A can show `rate_fail_share = 1.0` after “tech-only” search (confirm twin rejects radio). Mixing Alt5 rows into the same narrative table as Alt1 without explaining that switch misleads readers.

### Are numbers safe for the IEEE letter TBD cells?

**No — not yet.**  
Safe to say in prose (after a fixed couple exists): Alt1/3/4 *directionally* support H1–H3 under their own twins. Unsafe to paste any current S1 row into `tab:fail` while (a) Alt2/SUMO/O-RAN stack is missing, (b) Alt5 (the letter’s proposed couple) inverts H3, (c) Alt4 is not an LLM, and (d) several alts fail the letter’s own 1% band claim.

---

## 5. Recommendation

**Trust for letter-body *direction* (not for TBD digits):** the **Alt1 ↔ Alt3** agreement — exhaustive short-list search, C cash/rate fails at 0, H3 with C below A and B. Prefer **Alt3** as the denser single-twin reference if one analytical and one DES-style number set are needed for debugging; treat **Alt1** as the fast search/debug twin the letter already assigns that role. **Alt4** is a useful sensitivity check that H1–H3 survive a 64-proposal budget, but must be labeled heuristic, not LLM.

**Do not trust for letter body / `tab:fail`:** **Alt5** as currently measured (inverted H3, nonzero C rate_fail, `within_1pct_band=false`). Fix or replace before claiming “analytical search + standards confirm.”

**Must fix before filling TBD:**

1. Implement or wire a true **Alt2 confirmation** backend matching Table `tab:std` (at least honesty about no-SUMO / no full O-RAN if still approximated), and re-run the **Alt5 couple** until H2/H3 match letter wording (C rate_fail = 0 on returned plans; C accepted < A and < B by >0.01) *or* change the letter’s couple claim.
2. Freeze **one** twin implementation (or pin shared library + version) so A/B/C shares are not re-tuned per branch.
3. Either run a **real LLM proposer** for Alt4 under a fixed prompt/seed protocol, or rewrite Alt4’s letter role to “heuristic proposer + evaluate API.”
4. Restore **`within_1pct_band: true`** on whatever row will be cited (more seeds, jackknife-stable estimator, or soften the 1% sentence).
5. Paper 1: address **seed-0** loss-penalty dominance before any Paper 1 mean \(J\) is quoted next to a 1% claim.

**Coordinator action:** keep `letter.tex` TBD cells blank; use this memo only.

---

## Appendix — Paper 1 campaign50 (same review pass)

Source: `origin/cursor/paper1-campaign50-54b5` → `papers/paper1/experiments/campaign50/results.json`.

| Cond | mean \(J\) | viol. share | mean elapsed (s) | within_1pct (obj / viol / time) | mean NDT calls | n_feasible |
|---|---:|---:|---:|---|---:|---:|
| A | 0.4331764031077593 | 0.02 | 0.005853818799999573 | false / false / false | 75.0 | 49 |
| B | 0.4892920895098702 | 0.02 | 0.0005783934399998714 | false / false / false | 5.0 | 49 |
| C | 0.4287366649725616 | 0.02 | 0.15503411400000033 | false / false / false | 1290.76 | 49 |

- Only seed **0** has `constraint_violation: true` (A/B/C); its `objective` ≈ `20.17` dominates means (`NOTES.md` + `runs[]`).
- Condition B is a seeded heuristic proposer (no LLM), per `NOTES.md` — parallel caveat to Paper 2 Alt4.
- **Not** safe for Paper 1 letter TBD under the 1%-of-mean acceptance rule as written.
