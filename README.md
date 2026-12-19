# NetCity

A small SimCity-style game about growing a 6G network. You start with a two-site village and $150k. Build macro towers, small cells and sub-THz hotspots; the city then runs live. The city runs live on a world model of stocks and flows: people choose between you and a rival operator whose quality keeps rising, demand per person grows, sites wear out, and costs and taxes follow. There are no scripted win or lose rules; you lose when cash runs out or everyone switches to the rival, and an outlook panel projects where the company is heading. See `docs/game-design.md`.

Run it: `cd web && npm install && npm run dev`, then open the printed address. Tests for the game rules: `npm run test:game`. Game code lives in `web/src/game/`.

**Feasibility (math + solver):** `docs/feasibility.md`. Exact engine certificates: `cd web && npm run feasibility`. Fleet LP / horizon MIP: create `.venv-feasibility` once (`python3 -m venv .venv-feasibility && .venv-feasibility/bin/pip install -r web/scripts/requirements-feasibility.txt`), then `cd web && npm run feasibility:solver`.

The earlier network digital twin (radio simulation, Lab, agents, missions) is kept at `/twin` and described below.

# NetCity 6G: a SimCity-style 6G network digital twin

An isometric city you run locally. Cars, buses, trucks, ambulances and robotaxis
drive through it on SUMO-controlled roads with working traffic lights; commuters,
students, tourists and office workers walk the sidewalks; IoT sensors report in.
Base stations serve all of them, O-RAN style AI agents manage the network, and an
AI Network Advisor (a local Qwen model) suggests what to build or change next.

You build the network the way you'd zone a city in SimCity: place macro towers,
mmWave small cells and 6G sub-THz access points, then watch coverage, load, energy,
per-neighbourhood service and citizen happiness respond in real time. Switch the
day's traffic profile, trigger a concert, rush hour or a cell outage, follow a
single car or person, and apply the advisor's recommendations with one click.

Changes don't go live on a hunch. An **Experiment Lab** turns every problem into
hypotheses, forks the city into parallel what-if worlds, and climbs a fidelity
ladder (learned world model, frozen-crowd re-solve, rollouts, multi-seed
ensemble, adversarial stress battery) until it has enough evidence to clear a
change across the trust boundary. **Missions** score you on outcomes, budget
and evidence discipline.

![screenshot](docs/screenshot.png)

## Run it

Requirements: Python 3.10+ (with `venv`), Node.js 20+.

```bash
./dev.sh
```

Then open http://127.0.0.1:3417. The first run creates `web/sim/.venv` and installs
SUMO from PyPI (`eclipse-sumo`), so you don't need a system-wide SUMO install.
Ports can be changed with `SIM_PORT` and `WEB_PORT`.

Run the two parts separately:

```bash
cd web/sim && .venv/bin/uvicorn twin.api:app --host 127.0.0.1 --port 8765
cd web && SIM_URL=http://127.0.0.1:8765 npx next dev -H 127.0.0.1 -p 3417
```

Tests: `cd web/sim && .venv/bin/python -m pytest`

### Without Python (in-browser engine)

Without `SIM_URL` (plain `cd web && npm run dev`, or the published app), the UI runs the same `web/sim/twin` package inside the tab with
[Pyodide](https://pyodide.org) in a Web Worker (`web/public/twin/worker.js`,
dispatching through `twin/bridge.py`). `npm run dev` and `npm run build` pack
the Python sources into `web/public/twin/twin-py.json` first. In this mode
traffic uses the built-in grid model instead of SUMO, the advisor answers with
its built-in analyst instead of the local LLM, and each browser tab has its
own city. The Pyodide runtime and numpy are self-hosted: `npm run dev` and
`npm run build` copy them from the pinned `pyodide` npm package into
`web/public/pyodide/` (git-ignored, cached for a year by the browser). If that
copy is missing the worker falls back to the jsDelivr CDN.

### SemIf coach (live game recommendations)

NetCity’s in-game coach uses **SemIf-style direct letter logits** (no heuristic ranking). A fixed panel shows the recommendation with **Apply** / **Dismiss** / **Refresh**, and highlights the target cell on the map.

By default the API tries a local Python SemIf server (`SEMIF_BASE_URL`, default `http://127.0.0.1:9876`). If that is unreachable — as on the published app — it scores in-process with `@huggingface/transformers` and `onnx-community/Qwen2.5-0.5B-Instruct` (same A/B/C… slot readout). The first in-process call may take a short warm-up while weights download.

Optional local Python SemIf (faster after warm, matches research scripts):

1. Clone [SemIf](https://github.com/TheoLeeCJ/SemIf-OpenJev) and install a CPU torch + transformers venv (see `scripts/semif/README.md`).
2. Start the server: `SEMIF_DIR=/tmp/SemIf python scripts/semif/semif_server.py --port 9876`

### Local LLM for the AI advisor (optional)

The advisor works without an LLM: every recommendation is found and tested by the
simulator itself, and questions get a built-in answer. With a local model it also
writes a plain-English explanation for each recommendation and answers free-form
questions. The default is Qwen3 4B Instruct on [Ollama](https://ollama.com):

```bash
ollama serve &                               # if it isn't already running
ollama pull qwen3:4b-instruct-2507-q4_K_M    # ~2.5 GB
```

The engine checks for it every 30 s, so you can start Ollama at any time. The
non-thinking "instruct" build is used on purpose: the plain `qwen3:4b` tag is a
reasoning model that spends its token budget thinking before it answers. On a
laptop CPU an answer takes roughly 10–40 s.

| Variable | Default | Purpose |
| --- | --- | --- |
| `LLM_BASE_URL` | `http://127.0.0.1:11434/v1` | Any OpenAI-compatible endpoint (Ollama, llama.cpp, vLLM, LM Studio) |
| `LLM_MODEL` | `qwen3:4b-instruct-2507-q4_K_M` | Model name on that endpoint |
| `LLM_TIMEOUT_S` | `170` | Give up and fall back to the built-in answer after this long |
| `LLM_DISABLED` | unset | Set to `1` to never call an LLM |

### Qwen in the browser (optional)

In the Lab tab, **Load Qwen3 1.7B** downloads the model (about 1 GB, cached
after the first time) and runs it on your GPU with
[WebLLM](https://github.com/mlc-ai/web-llm). It needs a browser with WebGPU
(recent Chrome or Edge). It then plans experiments and, when no server-side
model is available, answers advisor questions. It is never the optimizer: it can
only reorder the candidates the engine generated, and only simulator evidence
clears a change. Without WebGPU the lab uses its built-in experiment selection.

## How to play

| Control | What it does |
| --- | --- |
| Drag, wheel, WASD / arrows, +/- | Pan and zoom; the minimap (bottom right) jumps anywhere |
| Click a car or person, then Follow | Camera tracks it; the inspector shows its live SINR, throughput and handovers |
| Tool palette (keys 1–5) | Inspect, place a Macro gNB / mmWave cell / sub-THz AP, bulldoze |
| Events | Arena concert, rush hour, cell outage, jump to night or morning |
| Overlays | SINR coverage map, serving band, all radio links |
| Live tab | Neighbourhood cards (click to fly there) and city KPIs |
| Traffic tab | Day profiles (weekday, weekend, festival, emergency), density and XR adoption sliders, live mix by vehicle type, persona and app |
| Advisor tab | AI recommendations with predicted impact, cost and the lab's evidence: Apply (once cleared), Override, Locate, Dismiss; measured outcomes; ask a question |
| Lab tab | Current investigation and hypothesis posteriors, candidate evidence cards, trade-off chart, world model vs simulator, time-travel branches, lab notebook and JSONL dataset export, the Qwen planner |
| Missions (header) | Concert night, festival afternoon, morning blackout, rush hour: timed, scored challenges |
| SMO tab | Toggle each rApp/xApp, set the operator intent (A1 policy) |
| Log tab | Every agent action with its reason |
| Space / Esc | Pause / cancel tool, stop following |

## The Experiment Lab

The lab runs in the background in small time slices, alongside the live city.

1. **Investigate.** An alert opens an investigation with competing hypotheses
   (capacity shortfall, slice misconfiguration, fault, load imbalance, mobility
   settings, energy policy). Each hypothesis proposes candidate actions.
2. **Pick the next experiment** by (expected gain + λ · information) / cost,
   with a bonus for candidates close to a decision.
3. **Climb the fidelity ladder** only as far as the decision needs:

   | Rung | What it does | Fidelity |
   | --- | --- | --- |
   | World model | Bayesian linear model trained on every simulator result | 0.50 |
   | Re-solve | Freezes the crowd and re-solves only the radio | 0.62 |
   | Rollout | Forks the whole twin and runs it 20 s ahead, paired with an unchanged fork | 0.80 |
   | Ensemble | Three paired rollouts with different random seeds | 0.90 |
   | Stress | Same change under +40% traffic, a macro site failure, an arena crowd and a handover storm | 0.95 |

4. **Decide with evidence.** Each candidate carries a confidence score built
   from fidelity, result stability, data freshness, world-model agreement,
   coverage and stress verification. Each action type has a required
   confidence; risky ones (new sites, sleeping cells, disabling agents,
   mobility changes) must also pass the stress battery. Only cleared candidates
   can be applied, unless you override, which is logged and costs mission points.

Where the world model and the simulator disagree, the model's trust drops and
the lab simulates more there. Snapshots every 30 simulated seconds let you
branch history ("what if I had done X at 09:04?") and check that a replay
reproduces what happened. Every simulated (state, action, outcome) pair is
kept and can be downloaded as JSON Lines.

`twin/gym.py` exposes the same primitives to code (`observe`,
`candidate_actions`, `simulate(action, level)`, `verify`, `act`, `fork`,
`rollback`, `dataset`) for agents and experiments outside the UI.
[docs/research-map.md](docs/research-map.md) places this design against
current work on telecom world models, multi-fidelity optimisation, causal
twins and verified deployment, and lists five experiments it could support.

## Running the network on a budget

A SimCity-style loop with three numbers. You start small: two sites, $150k and a quiet village that grows busier every day, so you
add sites where the red districts are and the network grows with the city. You start with limited cash. Each district pays taxes in proportion to how well it is served,
and every site costs a flat upkeep per day (sleeping sites cost less). The top bar shows cash and net per day; one operating day is 180
simulated seconds. Traffic and the tax base grow 10% of the full city per day, so doing nothing stalls and then loses income.

- **Build** from the tool palette (prices on the buttons). Sites take 12 to 40 seconds to build. **Sell** refunds half of the price.
- **Budget tab:** cash and income-vs-upkeep charts, taxes and the share served by district, and the price list. The red districts are
  where to build next; the coverage heatmap shows why.
- All figures are game assumptions and live in `web/sim/twin/economy.py`. In scripted 8-day runs, building the advisor's best
  sites roughly doubled net income while doing nothing let it decay, and building at random spots lost money.
- A fuller model (subscribers, ROI projections, MIMO upgrades, agent licences) is kept under the git tag `backup-full-economy-2026-12-18`.

## Benchmarks

`cd web/sim && python -m bench.run all` builds paired outcome tables, then runs E1 (adaptive fidelity vs baselines), E2 (label
acquisition for the world model), E3 (falsification search) and a planner comparison against open models served by Ollama, and writes
[`docs/benchmarks.md`](docs/benchmarks.md). Subcommands: `tables`, `e1`, `e2`, `e3`, `planners`, `report`. The committed tables make E1, E2
and the report reproducible in seconds. In the Lab, expand a candidate and press **Search** to hunt for scenarios that break the
service level (cheap scan, then high-fidelity confirmation).

## Missions

Each mission resets the city to a set time and situation and runs for 4–5
simulated minutes. Score = 60% objectives held (each needs to hold 80% of the
time after a 20 s grace period, judged on a 10 s rolling average) + 20% staying within budget + 20% evidence
discipline (changes the lab cleared count fully, overrides only partly).
Grades run from S down to D.

A coloured halo under each device shows its service: green is served, amber is
degraded, red is starved, no halo means idle. Moving dots along a radio link are
downlink packets; they move faster for higher throughput. Red and amber map
bubbles are live alerts, purple "AI" bubbles are advisor recommendations; click
either. The ticker under the header is the city's news feed.

## What runs under the hood

```
web/sim/twin/
  world.py              City: SUMO netgenerate road grid + zoned buildings, parks, arena
  mobility/vehicles.py  SUMO via libsumo/TraCI: vehicle types, time-of-day trip flows, traffic
                        lights (falls back to a grid model if SUMO is missing)
  mobility/pedestrians.py  Persona-driven pedestrians on sidewalks (office, commuter, student, tourist)
  traffic.py            Day profiles, per-persona/vehicle app mixes (video, XR, cloud, V2X, tele-op,
                        haptics, telemetry), on/off sessions, diurnal load
  insights.py           Neighbourhood KPIs, citizen happiness, alerts and news feed
  advisor.py            AI Network Advisor: finds problems, tests each fix in a what-if copy of
                        the network, applies it on request and measures the outcome
  llm.py                Optional local LLM client (OpenAI-compatible) for explanations and Q&A
  ran/channel.py        3GPP TR 38.901 UMa/UMi path loss, ray-traced LOS against buildings,
                        spatially consistent shadowing, gaseous absorption at mmWave/sub-THz
  ran/cells.py          Macro 3.5 GHz, mmWave 28 GHz, sub-THz 140 GHz + EARTH power model
  ran/network.py        SINR with co-channel interference, band-priority cell selection,
                        max-min fair per-slice scheduling (work-conserving, URLLC admission
                        control), latency model
  engine.py             Tick loop, A3 handover with hysteresis/TTT, RLF, KPIs, scenarios
  smo/agents.py         O-RAN SMO automation (below)
  api.py                FastAPI service consumed by the UI (./dev.sh)
  actions.py            Action vocabulary, capex, required confidence per action type
  lab.py                Experiment Lab: investigations, fidelity ladder, world model, confidence,
                        trust boundary, time travel, Pareto front, dataset
  missions.py           Scored missions
  gym.py                TwinGym: programmatic observe / simulate / verify / act / fork / rollback
  bridge.py             Same routes as plain calls, for the in-browser Pyodide engine
web/                    Next.js + Tailwind + shadcn/ui, canvas isometric renderer
```

**SMO / RIC agents**

| Agent | Where | Interface | Method |
| --- | --- | --- | --- |
| Energy Saver | Non-RT RIC rApp | O1 | Tabular Q-learning with a safety shield; sleeps/wakes capacity cells |
| Self-Healing | Non-RT RIC rApp | O1 | Outage detection, neighbour power/CIO compensation, crew dispatch |
| Load Balancer | Near-RT RIC xApp | E2 | Epsilon-greedy bandit over Cell Individual Offset steps |
| Slice Assurance | Near-RT RIC xApp | E2 | Feedback control of eMBB/URLLC/mMTC PRB quotas against the A1 latency target |
| Mobility Robustness | Near-RT RIC xApp | E2 | Tunes hysteresis and time-to-trigger from ping-pong and RLF rates |

**Fidelity notes**

- Vehicle movement comes from SUMO, a real traffic simulator. Radio uses
  standard 3GPP formulas evaluated against the actual city geometry.
  Scheduling is system-level (per-cell resource shares), not packet- or
  symbol-level like ns-3.
- The day clock is compressed: 1 simulated physics second advances the clock
  by 30 seconds, so a full day takes about 48 minutes at 1× speed.
- Sub-THz parameters (bandwidth, gains, blockage) are forward-looking 6G
  assumptions, not a finalised standard.
