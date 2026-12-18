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

When nothing answers on `/api` (plain `cd web && npm run dev`, or the published
app), the UI runs the same `web/sim/twin` package inside the tab with
[Pyodide](https://pyodide.org) in a Web Worker (`web/public/twin/worker.js`,
dispatching through `twin/bridge.py`). `npm run dev` and `npm run build` pack
the Python sources into `web/public/twin/twin-py.json` first. In this mode
traffic uses the built-in grid model instead of SUMO, the advisor answers with
its built-in analyst instead of the local LLM, and each browser tab has its
own city. The first visit downloads about 10 MB (Python and numpy) from the
jsDelivr CDN.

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
| Advisor tab | AI recommendations with predicted impact and cost: Apply, Locate, Dismiss; measured outcomes; ask a question |
| SMO tab | Toggle each rApp/xApp, set the operator intent (A1 policy) |
| Log tab | Every agent action with its reason |
| Space / Esc | Pause / cancel tool, stop following |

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
