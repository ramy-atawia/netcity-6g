# NetCity improvement plan

**Status:** proposal — not started. Awaiting approval before any code.  
**Date:** 2026-12-18  
**Live app:** https://netcity-6g.apps.grok.bot  
**Related:** `docs/game-design.md`, `web/src/game/`

This plan turns NetCity from “full complexity on day one” into a **learn-as-you-play** product: complexity unlocks in stages, and every session can produce **flight-recorder data** so we can tell *expected world-model behaviour* from *model faults* and from *bad balance*.

---

## 1. Goals

| Goal | Meaning |
| --- | --- |
| **G1 — Progressive disclosure** | A new player starts with a solvable village. Rival, wear, outlook, and events appear only when the current layer is understood (or when the player opts into Full). |
| **G2 — Observable model** | Every play session can emit structured logs and invariant checks. Design review uses data, not gut feel alone. |
| **G3 — Fair challenge curve** | Early game is tight but fair; mid game is the decision peak; late game does not become a cash printer while share quietly dies. |
| **G4 — One world model** | Stages freeze or hide parts of the *same* model. We do not maintain parallel engines. |
| **G5 — Keep the twin** | `/twin` stays available; the game does not depend on Pyodide for the default path. |

### Non-goals (for this roadmap)

- Replacing the game with the full 3GPP twin as the default experience.
- Multiplayer / real rival AI agents in v1 of this plan.
- Fitting parameters to real operator ARPU/churn data (keep game-scale caricature; document it).
- Auth, accounts, or cloud save (browser `localStorage` + downloadable logs are enough).

---

## 2. Current state (baseline)

### What works

- Stocks-and-flows world model with rival, wear, crowds, outlook.
- Idle fails (~day 18); careless fails fast; sensible survives.
- Overlap demand sharing and empty-tile phantom load fixed.
- Deterministic seeded RNG; tests in `npm run test:game`.

### What’s wrong for learning and challenge

| Issue | Evidence | Impact |
| --- | --- | --- |
| Everything is on at once | UI shows rival, wear, service, outlook, events immediately | Cognitive overload; hard to learn cause and effect |
| Early net is deeply negative | Start ≈ −$216/h; best first build can worsen net before growth | Feels broken before the loop kicks in |
| Late cash snowball | Sensible bot ≈ $1.1M by day 46 with only ~15% share | Survival stops being interesting |
| “Thriving” almost unreachable | Strong player still “profitable-shrinking” | No positive mastery signal |
| No in-session proof of model health | Only offline unit tests | Can’t tell “harsh but correct” from “bug” while playing |

### Design principle for fixes

> If an **invariant** fails → fix the **model**.  
> If invariants pass but the session feels unfair → fix **params / stage gating / UX copy**.  
> Never encode “win by day N” as a hardcoded rule; keep outcomes emergent from the model.

---

## 3. Architecture target

```
┌─────────────────────────────────────────────────────────┐
│  GameApp (UI)                                            │
│  - stage-aware chrome (hide frozen systems)              │
│  - Diagnostics panel (optional)                          │
│  - Download flight log                                   │
└───────────────┬─────────────────────────────────────────┘
                │ actions + tick
┌───────────────▼─────────────────────────────────────────┐
│  engine.ts — single world model                          │
│  - evaluate / advance / outlook / build / sell / service │
│  - StageMask: which stocks/flows are active              │
└───────┬─────────────────────────┬───────────────────────┘
        │                         │
┌───────▼────────┐       ┌────────▼────────┐
│  params.ts     │       │  recorder.ts    │
│  (tunables)    │       │  ring buffer    │
└────────────────┘       │  invariants     │
                         │  export JSON    │
                         └─────────────────┘
```

### New modules (proposed)

| Module | Responsibility |
| --- | --- |
| `web/src/game/stages.ts` | Stage definitions, unlock predicates, what each stage freezes |
| `web/src/game/recorder.ts` | Append-only ring buffer, invariant runners, export/import |
| `web/src/game/diagnostics-panel.tsx` | UI for live series + fault banners + download |
| `web/scripts/analyze-log.ts` | Offline: plot/summarize a downloaded JSON log |
| `docs/invariants.md` | Living list of invariants and “expected harsh” checks |

### Stage mask (conceptual)

For each stage, a mask controls:

- `rivalActive` — if false, `rivalQuality` frozen at `rivalStart` and choice uses a fixed soft baseline  
- `wearActive` — if false, wear stays 0, no outages from wear, service tool hidden  
- `eventsActive` — if false, no crowds  
- `outlookVisible` — UI only  
- `demandGrowthActive` — if false, `demandScale = 1` (optional for Phase 0 teaching)

The mask is applied *inside* `advance` / `evaluate`, so outlook and bots respect the same stage.

---

## 4. Progressive complexity — stages in detail

### Stage 0 — Village (teach money + coverage)

**Player sees:** map, build (macro + small only), sell, cash, taxes, upkeep, day/night phase, simple “served / struggling / unserved” colours.  
**Hidden:** rival bar, service, outlook, events, sub-THz (optional: unlock sub-THz at stage 1 or 2).  
**Model on:** coverage, load sharing, taxes, upkeep, energy; **frozen:** rival, wear, events; **soft:** lower overhead so first good builds can reach positive net within ~1–2 days.  
**Teaching goal:** “Blocks only pay when covered; overloaded sites earn less; night costs more relative to income.”  
**Exit when (any):**

- Flight recorder: 2 consecutive hours with `net > 0`, **or**
- Player has built ≥ 2 sites beyond the starter pair, **or**
- Manual: player chooses “Introduce competition”

**Success metric for Stage 0:** ≥70% of test sessions that build at least one well-placed small cell leave Stage 0 without going broke.

---

### Stage 1 — Rival (teach churn / market share)

**Reveal:** quality bar (you vs rival), market share, log lines about switching.  
**Model on:** rival curve + join/leave choice.  
**Still frozen:** wear/outages (or wear accumulates silently but no outages yet — prefer fully frozen for clarity).  
**Teaching goal:** “Happy coverage is not enough if the rival’s offer is better; standing still loses share.”  
**Exit when:**

- Share has both risen and fallen at least once, **or**
- Rival quality − your sat has crossed ±0.05 twice, **or**
- Manual continue

**Success metric:** Idle-in-Stage-1 loses on schedule; a builder who expands keeps share from collapsing to &lt;5% for 10 days.

---

### Stage 2 — Wear & service (teach opex / maintenance)

**Reveal:** service tool, wear % on hover, outages.  
**Model on:** wear, maintenance cost, outage chance.  
**Teaching goal:** “Cheap coverage that you never service becomes expensive and breaks.”  
**Exit when:** player has serviced once **or** survived one outage **or** wear on any site &gt; 0.5 with a warning understood (ack in UI).

---

### Stage 3 — Outlook (teach planning)

**Reveal:** 20-day outlook panel.  
**Teaching goal:** “The model can show where you’re heading if you take no further actions — including no servicing.”  
**Exit when:** player has seen outlook change after a meaningful build (recorded: verdict or `insolventInDays` improved).

---

### Stage 4 — Full / events (teach shocks)

**Reveal:** crowds and any remaining systems; sub-THz if not earlier.  
**Model on:** everything current Full has.  
**Optional later stages (backlog):** loans, spectrum fees as a choice, slices, link into `/twin` for a “lab mission.”

### Mode switch (always available)

| Mode | Behaviour |
| --- | --- |
| **Learn** | Starts at Stage 0; auto-unlocks via predicates |
| **Standard** | Starts at Stage 4 (today’s Full game), recorder on |
| **Sandbox** | Stage 4, events off, optional pause (if we reintroduce pause only here) |

---

## 5. Flight recorder — detailed design

### 5.1 Storage

- In-memory ring buffer: last **N = 2 000** records (≈ 500 game hours ≈ 20 days at 0.25 h/step).  
- Also persist last session summary in `localStorage` (metadata only, not full buffer if large).  
- Export: single JSON file `netcity-flight-YYYYMMDD-HHMM.json`.

### 5.2 Record schema (v1)

```ts
type FlightLog = {
  version: 1;
  seed: number;
  stage: number;
  mode: "learn" | "standard" | "sandbox";
  paramsHash: string;          // hash of DEFAULT_PARAMS
  startedAt: string;           // ISO wall clock
  records: FlightRecord[];
  invariantFailures: InvariantFailure[];
};

type FlightRecord =
  | { kind: "tick"; t: number; cash: number; pop: number; share: number;
      sat: number; hap: number; rival: number; demand: number;
      income: number; cost: number; net: number;
      parts: { overhead: number; upkeep: number; energy: number; maintenance: number };
      sites: number; events: number; stage: number }
  | { kind: "action"; t: number; action: "build" | "sell" | "service" | "restart" | "stage-up";
      detail: Record<string, unknown>; cashBefore: number; cashAfter: number }
  | { kind: "event"; t: number; event: "crowd" | "outage" | "stage-unlock"; detail: Record<string, unknown> }
  | { kind: "fault"; t: number; invariantId: string; message: string; data?: unknown };
```

### 5.3 When to sample

| Trigger | Record |
| --- | --- |
| Every `advance` step | `tick` (or every 1.0 h if buffer pressure — configurable) |
| build / sell / service / restart | `action` |
| crowd / outage / stage unlock | `event` |
| Invariant fail | `fault` + UI banner |

### 5.4 Invariants (model wrong if broken)

| ID | Check | Severity |
| --- | --- | --- |
| `I-empty-load` | If all `pop == 0`, every site `load == 0` | fault |
| `I-overlap-share` | For a synthetic probe (or sampled pairs): loads of overlapping sites sum to solo load within ε | fault |
| `I-cash-integral` | Δcash ≈ (income − cost) × dt within ε (no action that tick) | fault |
| `I-bounds` | pop ≥ 0, wear ∈ [0,1], sat ∈ [0,1], share ∈ [0,1] | fault |
| `I-serve-mono` | Holding pop fixed, adding a site that increases total capacity on an overloaded region must not decrease total served-people | fault (run as periodic probe, not every tick) |
| `I-outlook-pure` | `outlook(g)` does not mutate `g` | fault (unit + occasional runtime deep-freeze check) |

Failed invariants → red **Model fault** banner + auto-include in export. These are *not* “you played badly.”

### 5.5 Expected-behaviour checks (design signals, not faults)

| ID | Check | UI treatment |
| --- | --- | --- |
| `E-idle-pressure` | If no builds for D days and stage ≥ 1, outlook should trend declining/insolvent | amber “intended pressure” |
| `E-night-worse` | Median night net &lt; median day net over last 24 h | info |
| `E-build-helps` | Within 48 h of a build, outlook or share should improve *or* log explains overload | amber if neither |
| `E-service-helps` | After service, maintenance part falls on that site | info |

These feed the Diagnostics panel as **health of the design**, not crashes.

### 5.6 Offline analysis

`web/scripts/analyze-log.ts`:

- Print summary: duration, actions, faults, stage path  
- CSV or ASCII spark lines for cash, share, rival, net  
- Exit code ≠ 0 if any `fault` present (for CI on checked-in fixtures)

### 5.7 Privacy

Logs contain **no** personal data (local game only). Document that downloads stay on the user’s machine unless they share them.

---

## 6. Balance improvements (tied to stages)

Do **not** dump all retunes into Stage 4 at once. Layer them.

### 6.1 Stage 0 economy (fair tutorial)

| Lever | Direction | Why |
| --- | --- | --- |
| Starting overhead | Lower while stage 0 | So one good build can flip net positive |
| Starter coverage | Keep 2 sites | Village fantasy |
| Demand growth | Off or very low | Reduce moving-target confusion |
| Rival | Frozen | |

**Acceptance:** A scripted “one smart small cell” opening reaches `net > 0` within 48 game hours in ≥9/10 seeds.

### 6.2 Stage 1+ pressure (keep idle lethal)

| Lever | Direction | Why |
| --- | --- | --- |
| Rival ramp | Slightly slower than today’s day-6 jump to 70% | Teach before punish |
| Leave rate | Keep assertive | Idle still dies ~8–12 real minutes in Full |

**Acceptance:** Idle Full still lost by day 15–35; Learn mode Stage 0 alone does not require beating a rising rival.

### 6.3 Late-game anti-snowball (Stage 2+)

| Lever | Direction | Why |
| --- | --- | --- |
| Maintenance / wear | Stronger once wear active | Cash doesn’t go to $1M with flat share |
| Soft ARPU diminishing returns | Optional: taxScale effective ↓ as share ↑ | Realism caricature + challenge |
| Cap “free money” | Outlook thriving requires share **and** value up | Mastery signal |

**Acceptance:** Sensible bot survives but ends day 50 with cash in a band (e.g. $50k–$400k), not &gt; $1M; strong player can reach `thriving` at least once in a 50-day run.

### 6.4 Calibration loop (process)

1. Freeze stage masks.  
2. Run `calibrate.ts` **per stage** (stage 0 targets ≠ stage 4 targets).  
3. Commit params + a golden flight log fixture.  
4. CI: unit tests + `analyze-log` on fixtures.

---

## 7. UX plan

### 7.1 Learn mode first run

1. Short 3-line coach card (dismissible): cover blocks → end of day is continuous → watch cash.  
2. On stage unlock: modal with **one** new concept and what to click.  
3. Never dump the full design doc in-game.

### 7.2 Diagnostics (Standard + Learn)

- Toggle in footer: **Diagnostics**  
- Shows: last fault (if any), stage, spark lines, buttons **Download log** / **Copy summary**  
- If fault: persistent bar `Model fault: I-cash-integral — …`

### 7.3 Clarity copy fixes (quick wins)

- Outlook: keep “if you take no further actions.”  
- Early negative net: tooltip “Night and overhead mean you start slightly red; cover demand to flip it.” (Stage 0)  
- Rival: “People compare your block satisfaction to the rival’s offer.”

---

## 8. Testing strategy

| Layer | What | Command / artefact |
| --- | --- | --- |
| Unit | Invariants, stage masks, cash integral, overlap | `npm run test:game` |
| Bot | idle / sensible / careless / strong per stage | `bots.ts` + calibrate |
| Flight fixtures | Checked-in logs with known outcomes | `scripts/analyze-log.ts` |
| Manual | Play Learn 0→1→2 once; export log; review | Human + analyze script |
| Regression | Phantom load + overlap tests stay forever | existing tests |

---

## 9. Delivery phases (implementation order)

Each phase ends with: tests green, log downloadable, **your approval** before merge to `main` / publish (per standing preference).

### Phase A — Flight recorder foundation *(start here)*

**Ship:**

- `recorder.ts` wired into `advance` / actions  
- Invariants I-empty-load, I-cash-integral, I-bounds, I-outlook-pure  
- Diagnostics panel + JSON download  
- `analyze-log.ts` MVP  
- Docs: `docs/invariants.md`

**Does not change** game balance or hide systems yet.  
**Why first:** You can play Full today and already separate faults from feel.

**Estimate of work:** recorder + UI + 4 invariants + script + docs.

---

### Phase B — Learn Stage 0 + 1

**Ship:**

- `stages.ts` + mode Learn / Standard  
- Stage 0 mask (rival/wear/events off; softer overhead)  
- Stage 1 rival reveal + unlock predicates  
- Coach cards  
- Stage-specific bot tests  

**Acceptance:** scripted openings; idle still fails in Standard.

---

### Phase C — Stages 2–4 + late-game retune

**Ship:**

- Wear/service unlock, outlook unlock, events unlock  
- Anti-snowball param pass + thriving reachable for strong bot  
- Recalibrate Full; update `game-design.md`  

---

### Phase D — Analysis workflow polish

**Ship:**

- Richer `analyze-log` (charts via canvas or SVG report)  
- “Share log with agent” instructions  
- Optional: fixture CI job  

---

### Phase E — Backlog (later)

- Pause only in Sandbox  
- Soft ARPU diminishing returns as explicit param  
- Bridge mission: “Open this town in `/twin`”  
- Difficulty presets that only change `params.ts`  
- Multiplayer rival (out of scope until A–C stable)

---

## 10. Success metrics (how we know the plan worked)

| Metric | Target |
| --- | --- |
| New player can explain coverage→tax after Stage 0 | Qualitative playtest |
| Invariant faults in normal play | 0 per session |
| Idle Standard time-to-lose | 8–12 real minutes |
| Strong bot reaches thriving within 50 days | ≥1 run in 5 seeds |
| Sensible day-50 cash | Within agreed band (set in Phase C) |
| You can download a log and we can answer “bug or balance?” in one pass | Process metric |

---

## 11. Risks and mitigations

| Risk | Mitigation |
| --- | --- |
| Stage masks fork the model accidentally | One evaluate/advance path; masks only gate terms |
| Recorder hurts frame budget | Sample ticks every 1 h; cap buffer; no UI work on tick hot path |
| Learn mode too easy → bad habits in Full | Standard mode default for returning players; Learn clearly labelled |
| Unlock predicates feel arbitrary | Prefer measurable recorder predicates; always allow manual skip |
| Param churn breaks old saves | Bump `STORAGE_KEY` per breaking stage schema; offer “abandon save” |

---

## 12. Decision log (fill as we go)

| Date | Decision | Rationale |
| --- | --- | --- |
| 2026-12-18 | Outcomes stay emergent (no hardcoded win tiers) | User direction + SimCity-style model |
| 2026-12-18 | Progressive stages + flight recorder | Learn + verify |
| 2026-12-18 | Phase A first | Observation before retune |
| 2026-12-18 | Default clock Slow (~72s/day) + speed control | Player can observe and act |
| 2026-12-18 | Math formulation + PuLP/HiGHS feasibility checks | Prove idle pressure + solvable survival (see `docs/feasibility.md`) |

---

## 13. Approval checklist

Before implementation starts, confirm:

1. **Start with Phase A** (recorder + diagnostics), then B, then C?  
2. **Learn mode** auto-unlock vs player-controlled “Next concept” only?  
3. **Default mode** for the live app after ship: Learn or Standard?  
4. Any Phase E item that should jump the queue?

---

*End of plan. No code from this document has been applied yet.*
