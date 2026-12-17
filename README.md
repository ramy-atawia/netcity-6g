# NetCity 6G: a SimCity-style 6G network digital twin

An isometric city you run locally. Cars, pedestrians and IoT sensors move through
it, base stations serve them, and O-RAN style AI agents manage the network. You
build the network the way you'd zone a city in SimCity: place macro towers, mmWave
small cells and 6G sub-THz access points, then watch coverage, load, energy and
service levels respond. You can also trigger events such as a concert, rush hour or
a cell outage and see how the agents react.

![screenshot](docs/screenshot.png)

## Run it

Requirements: Python 3.10+ (with `venv`), Node.js 20+.

```bash
./dev.sh
```

Then open http://127.0.0.1:3417. The first run creates `sim/.venv` and installs
SUMO from PyPI (`eclipse-sumo`), so you don't need a system-wide SUMO install.
Ports can be changed with `SIM_PORT` and `WEB_PORT`.

Run the two parts separately:

```bash
cd sim && .venv/bin/uvicorn twin.api:app --host 127.0.0.1 --port 8765
cd web && SIM_URL=http://127.0.0.1:8765 npx next dev -H 127.0.0.1 -p 3417
```

Tests: `cd sim && .venv/bin/python -m pytest`

## How to play

| Control | What it does |
| --- | --- |
| Tool palette (keys 1–5) | Inspect, place a Macro gNB / mmWave cell / sub-THz AP, bulldoze |
| Events | Arena concert, rush hour, cell outage, jump to night or morning |
| Overlays | SINR coverage map, serving band, radio links |
| SMO agents tab | Toggle each rApp/xApp, set the operator intent (A1 policy) |
| Decisions tab | Live log of every agent action with its reason |
| Space / Esc | Pause / cancel tool |

Device colours show service quality: green means served, amber means degraded,
red means starved, white means idle.

## What runs under the hood

```
sim/twin/
  world.py              City: SUMO netgenerate road grid + zoned buildings, parks, arena
  mobility/vehicles.py  SUMO via libsumo/TraCI (falls back to a grid model if SUMO is missing)
  mobility/pedestrians.py  Random-waypoint pedestrians on sidewalks, event crowds
  traffic.py            Per-device apps (video, XR, V2X, haptics, sensors), on/off sessions, diurnal load
  ran/channel.py        3GPP TR 38.901 UMa/UMi path loss, ray-traced LOS against buildings,
                        spatially consistent shadowing, gaseous absorption at mmWave/sub-THz
  ran/cells.py          Macro 3.5 GHz, mmWave 28 GHz, sub-THz 140 GHz + EARTH power model
  ran/network.py        SINR with co-channel interference, band-priority cell selection,
                        max-min fair per-slice scheduling (work-conserving), latency model
  engine.py             Tick loop, A3 handover with hysteresis/TTT, RLF, KPIs, scenarios
  smo/agents.py         O-RAN SMO automation (below)
  api.py                FastAPI service consumed by the UI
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
