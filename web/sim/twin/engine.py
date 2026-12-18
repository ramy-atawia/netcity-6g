"""The digital twin: orchestrates mobility, traffic, RAN and SMO agents per tick."""

from __future__ import annotations

import copy
import threading
from collections import deque
from dataclasses import dataclass

import numpy as np

from .mobility.pedestrians import Pedestrians
from .mobility.vehicles import GridVehicles, make_vehicles
from .ran.cells import CELL_TYPES, SLICES, Cell
from .ran.network import QOUT_SINR_DB, RadioNetwork, schedule
from .smo.agents import INTENTS, Decision, make_agents
from .advisor import Advisor
from .insights import Insights
from .llm import LocalLLM
from .economy import BUILD_TIME_S, Economy
from .economy import start_growth
from .traffic import APP_LABELS, APP_NAMES, PERSONAS, PROFILES, VEHICLE_TYPES, Session, TrafficModel, diurnal
from .world import World, build_world

CLOCK_SCALE = 30.0  # simulated wall-clock seconds per physics second (compressed day)
DT = 1.0
KIND_CODE = {"vehicle": 0, "pedestrian": 1, "iot": 2}
ENERGY_PRICE_PER_KWH = 0.20
HEATMAP_RES = 24.0
MAX_CELLS = 60

SCENARIOS = {
    "stadium": "Arena concert: crowd surge with XR streaming",
    "rush_hour": "Rush hour: +150 vehicles on the grid",
    "outage": "Cell outage: a random site loses power",
    "night": "Skip to 01:00 (low traffic)",
    "morning": "Skip to 07:30 (commute starts)",
}


@dataclass
class UEState:
    kind: str
    subtype: str
    session: Session
    serving: int = -1
    prev: int = -1
    last_ho: float = -1e9
    ho_timer: float = 0.0
    rlf_timer: float = 0.0


class Twin:
    def __init__(self, seed: int = 7, use_sumo: bool = True, small_start: bool = False):
        self.lock = threading.RLock()
        self.llm = LocalLLM()
        self.seed = seed
        self.use_sumo = use_sumo
        self.small_start = small_start
        self.light = False
        self.lab = None
        self.missions = None
        self.economy = None
        self._build()
        from .lab import Lab
        from .missions import Missions
        Lab(self)
        self.missions = Missions(self)

    # ------------------------------------------------------------------ setup
    def _build(self) -> None:
        seed = self.seed
        self.economy = None
        self.world: World = build_world(seed, self.use_sumo)
        self.rng = np.random.default_rng(seed)
        self.radio = RadioNetwork(self.world.width, self.world.building_boxes)
        self.vehicles = make_vehicles(self.world, seed)
        self.pedestrians = Pedestrians(self.world, 200, seed + 1)
        self.traffic = TrafficModel(seed + 2)
        self.agents = make_agents(seed + 3)
        self.cells: list[Cell] = []
        self._next_cid = 1
        self.ues: dict[str, UEState] = {}
        self.iot_xy = self._place_iot(160)
        self.profile_key = "weekday"
        self.profile = copy.deepcopy(PROFILES["weekday"])
        self.t = 0.0
        self.clock = 7.5 * 3600
        self.speed = 2.0
        self.paused = False
        self.intent = "balanced"
        self.hyst_db = 2.0
        self.ttt_s = 2.0
        self.capex = 0
        self.events: deque = deque(maxlen=2000)
        self.decisions: deque[Decision] = deque(maxlen=200)
        self.history: deque[dict] = deque(maxlen=900)
        self.kpis: dict = {}
        self.scenarios: list[dict] = []
        self.repairs: dict[int, float] = {}
        self.topology_version = 0
        self._heatmap: tuple[int, dict] | None = None
        self._snapshot: dict = {}
        self._xy = np.zeros((0, 2))
        self._kinds = np.zeros(0, dtype=object)
        self._demand = np.zeros(0)
        self._thr = np.zeros(0)
        self._slice = np.zeros(0, dtype=int)
        self._subtypes: list[str] = []
        self.insights = Insights(self)
        self.advisor = Advisor(self)
        self._seed_network()
        self.capex = 0
        self.growth = start_growth(self.small_start)
        self.growth_rate = 0.0
        self.economy = Economy(self)
        self.insights.post("Good morning! The city wakes up on a weekday profile.", "info")

    def _place_iot(self, n: int) -> np.ndarray:
        pts = []
        for b in self.rng.choice(len(self.world.buildings), size=n):
            bd = self.world.buildings[b]
            side = self.rng.integers(4)
            u = self.rng.random()
            if side == 0:
                p = (bd.x0 + u * (bd.x1 - bd.x0), bd.y0 - 1)
            elif side == 1:
                p = (bd.x0 + u * (bd.x1 - bd.x0), bd.y1 + 1)
            elif side == 2:
                p = (bd.x0 - 1, bd.y0 + u * (bd.y1 - bd.y0))
            else:
                p = (bd.x1 + 1, bd.y0 + u * (bd.y1 - bd.y0))
            pts.append(p)
        return np.array(pts)

    def _seed_network(self) -> None:
        if self.small_start:
            self.add_cell("macro", 480, 480)
            self.add_cell("small", 480, 400)
            return
        for x, y in [(250, 250), (710, 250), (250, 710), (710, 710)]:
            self.add_cell("macro", x, y)
        for x, y in [(480, 400), (480, 565), (400, 480), (565, 480), (330, 640)]:
            self.add_cell("small", x, y)
        for x, y in [(480, 480), (800, 720), (880, 640)]:
            self.add_cell("subthz", x, y)

    # ------------------------------------------------------------- topology
    def _rooftop_height(self, ctype_key: str, x: float, y: float) -> float:
        h = CELL_TYPES[ctype_key].height
        for b in self.world.buildings:
            if b.x0 <= x <= b.x1 and b.y0 <= y <= b.y1:
                return max(h, b.h + 3.0)
        return h

    def add_cell(self, ctype_key: str, x: float, y: float, construct: bool = False) -> Cell:
        if ctype_key not in CELL_TYPES:
            raise ValueError("unknown cell type")
        if not (0 <= x <= self.world.width and 0 <= y <= self.world.height):
            raise ValueError("outside the city")
        with self.lock:
            if len(self.cells) >= MAX_CELLS:
                raise ValueError(f"the city already has the maximum of {MAX_CELLS} sites")
            for c in self.cells:
                if np.hypot(c.x - x, c.y - y) < 12:
                    raise ValueError("too close to an existing site")
            ct = CELL_TYPES[ctype_key]
            if self.economy is not None:
                self.economy.spend(ct.capex, ct.label)
            prefix = {"macro": "M", "small": "S", "subthz": "T"}[ctype_key]
            n = sum(1 for c in self.cells if c.ctype.key == ctype_key) + 1
            cell = Cell(self._next_cid, ct, float(x), float(y), self._rooftop_height(ctype_key, x, y),
                        f"{prefix}{n}-{self._next_cid}")
            cell.sleep_since = self.t
            self._next_cid += 1
            if construct and self.economy is not None:
                cell.build_left = BUILD_TIME_S[ctype_key]
                cell.sleep_since = self.t + cell.build_left
            self.cells.append(cell)
            self.capex += ct.capex
            self.topology_version += 1
            return cell

    def remove_cell(self, cid: int) -> None:
        with self.lock:
            before = len(self.cells)
            self.cells = [c for c in self.cells if c.cid != cid]
            if len(self.cells) == before:
                raise KeyError(cid)
            self.repairs.pop(cid, None)
            self.topology_version += 1

    def cell_by_id(self, cid: int) -> Cell | None:
        return next((c for c in self.cells if c.cid == cid), None)

    def neighbours(self, cell: Cell, factor: float = 1.6) -> list[Cell]:
        out = []
        for c in self.cells:
            if c.cid == cell.cid:
                continue
            d = np.hypot(c.x - cell.x, c.y - cell.y)
            if d < factor * max(cell.ctype.nominal_radius, c.ctype.nominal_radius * 0.6):
                out.append((d, c))
        return [c for _, c in sorted(out, key=lambda t: t[0])]

    def schedule_repair(self, cid: int, delay: float) -> None:
        self.repairs[cid] = min(self.repairs.get(cid, 1e18), self.t + delay)

    # ------------------------------------------------------- agent helpers
    def intent_weights(self) -> dict:
        return INTENTS[self.intent]

    def _near(self, cell: Cell) -> np.ndarray:
        if not len(self._xy):
            return np.zeros(0, dtype=bool)
        d = np.hypot(self._xy[:, 0] - cell.x, self._xy[:, 1] - cell.y)
        supported = {"macro": {"vehicle", "pedestrian", "iot"}, "small": {"vehicle", "pedestrian"},
                     "subthz": {"pedestrian"}}[cell.ctype.key]
        kinds_ok = np.array([k in supported for k in self._kinds], dtype=bool)
        return (d < cell.ctype.nominal_radius) & kinds_ok

    def demand_near(self, cell: Cell) -> float:
        m = self._near(cell)
        return float(self._demand[m].sum()) if m.any() else 0.0

    def unserved_near(self, cell: Cell) -> float:
        m = self._near(cell)
        if not m.any():
            return 0.0
        d = float(self._demand[m].sum())
        return max(0.0, d - float(self._thr[m].sum())) / max(d, 1e-9)

    def covering_macro_util(self, cell: Cell) -> float:
        macros = [c for c in self.cells if c.ctype.key == "macro" and c.active]
        if not macros:
            return 1.0
        return min(macros, key=lambda c: np.hypot(c.x - cell.x, c.y - cell.y)).prb_util

    def window_counters(self, window: float = 60.0) -> tuple[int, int, int]:
        ho = pp = rlf = 0
        for t, kind in self.events:
            if self.t - t > window:
                continue
            if kind == "ho":
                ho += 1
            elif kind == "pp":
                ho += 1
                pp += 1
            elif kind == "rlf":
                rlf += 1
        return ho, pp, rlf

    def clock_str(self) -> str:
        h = int(self.clock // 3600) % 24
        m = int(self.clock % 3600 // 60)
        return f"{h:02d}:{m:02d}"

    @property
    def hour(self) -> float:
        return (self.clock / 3600) % 24

    # ---------------------------------------------------------------- tick
    def tick(self) -> None:
        with self.lock:
            self._tick()

    def _scenario_effects(self) -> tuple[float, tuple[float, float] | None]:
        self.scenarios = [s for s in self.scenarios if s["ends"] > self.t]
        extra_veh = 0.0
        hotspot = None
        stadium_on = False
        for s in self.scenarios:
            if s["name"] == "rush_hour":
                extra_veh += 150
            if s["name"] == "stadium":
                stadium_on = True
                hotspot = self.world.zone("stadium").center
        self.traffic.xr_boost = 4.0 if stadium_on else 1.0
        if stadium_on:
            self.pedestrians.hotspot_share = 0.65
        elif self.pedestrians.hotspot is not None:
            self.pedestrians.set_hotspot(None)
        return extra_veh, hotspot

    def _tick(self) -> None:
        self.t += DT
        self.clock += DT * CLOCK_SCALE
        prof = self.profile
        load = diurnal(self.hour, prof["diurnal"])
        growth = self.growth
        extra_veh, hotspot = self._scenario_effects()

        for cid, when in list(self.repairs.items()):
            c = self.cell_by_id(cid)
            if c is None:
                del self.repairs[cid]
            elif self.t >= when:
                c.failed = False
                c.failed_for = 0
                del self.repairs[cid]
                self.topology_version += 1
        for c in self.cells:
            if c.build_left > 0:
                c.build_left = max(0.0, c.build_left - DT)
                if c.build_left == 0:
                    self.topology_version += 1
            c.failed_for = c.failed_for + DT if c.failed else 0.0
            if c.failed and c.failed_for > 240 and c.cid not in self.repairs:
                self.schedule_repair(c.cid, 0)

        # mobility -------------------------------------------------------
        self.vehicles.mix = prof["vehicleMix"]
        self.vehicles.target = int((50 + 170 * load) * prof["vehicleDensity"] * growth + extra_veh)
        veh = self.vehicles.step(self.hour, hotspot)
        stadium_extra = 220 if hotspot else 0
        self.pedestrians.mix = prof["personaMix"]
        self.pedestrians.resize(int((90 + 230 * load) * prof["pedDensity"] * growth + stadium_extra))
        self.pedestrians.step(DT, self.hour, speedup=1.5)
        self.traffic.xr_adoption = prof["xrAdoption"]
        n_iot = min(len(self.iot_xy), int(80 * prof["iotDensity"]))
        iot_xy = self.iot_xy[:n_iot]

        ids = [v.vid for v in veh] + self.pedestrians.ids + [f"iot{i}" for i in range(n_iot)]
        kinds = np.array(["vehicle"] * len(veh) + ["pedestrian"] * len(self.pedestrians.ids) + ["iot"] * n_iot, dtype=object)
        subtypes = [v.vtype for v in veh] + [PERSONAS[p] for p in self.pedestrians.persona] + ["iot"] * n_iot
        xy = np.vstack([
            np.array([[v.x, v.y] for v in veh]).reshape(-1, 2),
            self.pedestrians.pos.reshape(-1, 2),
            iot_xy.reshape(-1, 2),
        ])
        headings = np.concatenate([np.array([v.angle for v in veh]), np.zeros(len(ids) - len(veh))])

        live = set(ids)
        for k in [k for k in self.ues if k not in live]:
            del self.ues[k]
        states = []
        for uid, kind, sub in zip(ids, kinds, subtypes):
            st = self.ues.get(uid)
            if st is None:
                st = UEState(kind, sub, self.traffic.new_session(sub))
                self.ues[uid] = st
            self.traffic.step(st.session, sub, DT, load)
            states.append(st)
        demand = np.array([s.session.rate if s.session.active else 0.0 for s in states])
        slice_idx = np.array([s.session.slice_idx for s in states])
        active = demand > 0

        # radio ----------------------------------------------------------
        cells = self.cells
        cell_load = np.array([max(c.prb_util, 0.1) for c in cells])
        lr = self.radio.link_budget(cells, xy, kinds, cell_load)
        idx_of = {c.cid: i for i, c in enumerate(cells)}
        serving = np.full(len(ids), -1)
        for i, st in enumerate(states):
            serving[i] = self._mobility_management(i, st, lr, cells, idx_of, bool(active[i]))
        n = len(ids)
        sinr_serv = np.where(serving >= 0, lr.sinr_db[np.arange(n), np.maximum(serving, 0)] if len(cells) else -30, -30.0)
        thr, lat = schedule(cells, serving, sinr_serv, demand, slice_idx)

        self._xy, self._kinds, self._demand, self._thr = xy, kinds, demand, thr
        self._slice, self._subtypes = slice_idx, subtypes
        for c in cells:
            c.compute_power()

        # SMO / RIC ------------------------------------------------------
        for agent in self.agents:
            if agent.due(self.t):
                agent.last_run = self.t
                before = sum(c.sleeping for c in cells), sum(c.tx_boost_db for c in cells)
                for d in agent.decide(self):
                    self.decisions.appendleft(d)
                if before != (sum(c.sleeping for c in cells), sum(c.tx_boost_db for c in cells)):
                    self.topology_version += 1

        self._compute_kpis(states, kinds, demand, thr, lat, slice_idx, active, serving, load)
        self.insights.update(xy, active, demand, thr, lat, slice_idx, serving, self.intent_weights()["urllc_target_ms"])
        self.kpis["happiness"] = round(self.insights.happiness, 1)
        self.history[-1]["happiness"] = self.kpis["happiness"]
        self._grow()
        if self.light:
            return
        self.advisor.step()
        self._snapshot = self._build_snapshot(ids, kinds, xy, headings, serving, sinr_serv, thr, demand, states, cells)
        if self.economy is not None:
            self.economy.step()
        if self.missions is not None:
            self.missions.update()

    def _grow(self) -> None:
        from .economy import update_growth
        update_growth(self)

    def _mobility_management(self, i: int, st: UEState, lr, cells: list[Cell], idx_of: dict, active: bool) -> int:
        best = int(lr.serving[i])
        cur = idx_of.get(st.serving, -1)
        score = lr.score[i]
        if cur == -1:
            st.serving = cells[best].cid if best >= 0 else -1
            return best
        cell = cells[cur]
        keep = lr.keep[i, cur]
        if not np.isfinite(keep):
            if cell.sleeping:
                if best >= 0:
                    self._handover(st, cells[best].cid, active)
                    return best
                st.serving = -1
                return -1
            radio_lost = cell.failed or lr.sinr_db[i, cur] < QOUT_SINR_DB
            st.rlf_timer = st.rlf_timer + DT if radio_lost else 0.0
            st.ho_timer += DT
            if cell.failed or st.rlf_timer >= 2.0:
                if active:
                    self.events.append((self.t, "rlf"))
                st.prev, st.serving = st.serving, (cells[best].cid if best >= 0 else -1)
                st.ho_timer = st.rlf_timer = 0.0
                return best
            if best >= 0 and st.ho_timer >= self.ttt_s:
                self._handover(st, cells[best].cid, active)
                return best
            return cur
        st.rlf_timer = 0.0
        if best >= 0 and best != cur and score[best] > keep + self.hyst_db:
            st.ho_timer += DT
            if st.ho_timer >= self.ttt_s:
                self._handover(st, cells[best].cid, active)
                return best
        else:
            st.ho_timer = 0.0
        return cur

    def _handover(self, st: UEState, target: int, active: bool) -> None:
        if active:
            pingpong = target == st.prev and self.t - st.last_ho < 10
            self.events.append((self.t, "pp" if pingpong else "ho"))
        st.prev, st.serving = st.serving, target
        st.last_ho = self.t
        st.ho_timer = 0.0

    def _compute_kpis(self, states, kinds, demand, thr, lat, slice_idx, active, serving, load) -> None:
        cells = self.cells
        total_d = float(demand.sum())
        total_t = float(thr.sum())
        power_w = sum(c.power_w for c in cells)
        target = self.intent_weights()["urllc_target_ms"]
        u_mask = active & (slice_idx == 1)
        e_mask = active & (slice_idx == 0)
        urllc_ok = u_mask & (np.nan_to_num(lat, nan=1e9) <= target) & (thr >= 0.95 * demand)
        embb_ok = e_mask & (thr >= 0.8 * demand)
        ho, pp, rlf = self.window_counters()
        connected = active & (serving >= 0)
        lat_u = lat[u_mask & ~np.isnan(lat)]
        self.kpis = {
            "t": self.t,
            "clock": self.clock_str(),
            "trafficLevel": round(load, 3),
            "ues": int(len(states)),
            "activeUes": int(active.sum()),
            "connectedPct": round(float(connected.sum()) / max(int(active.sum()), 1), 4),
            "vehicles": int((kinds == "vehicle").sum()),
            "pedestrians": int((kinds == "pedestrian").sum()),
            "iot": int((kinds == "iot").sum()),
            "throughputGbps": round(total_t / 1000, 3),
            "demandGbps": round(total_d / 1000, 3),
            "satisfaction": round(total_t / total_d, 4) if total_d else 1.0,
            "embbSla": round(float(embb_ok.sum()) / max(int(e_mask.sum()), 1), 4),
            "urllcSla": round(float(urllc_ok.sum()) / max(int(u_mask.sum()), 1), 4),
            "urllcP95Ms": round(float(np.percentile(lat_u, 95)), 2) if len(lat_u) else 0.0,
            "powerKw": round(power_w / 1000, 3),
            "energyCostPerDay": round(power_w / 1000 * 24 * ENERGY_PRICE_PER_KWH, 1),
            "bitsPerJoule": round(total_t * 1e6 / max(power_w, 1) / 1e6, 3),
            "cellsActive": sum(c.active for c in cells),
            "cellsSleeping": sum(c.sleeping for c in cells),
            "cellsFailed": sum(c.failed for c in cells),
            "hoPerMin": ho,
            "rlfPerMin": rlf,
            "pingPongPct": round(pp / max(ho, 1), 3),
            "hysteresisDb": self.hyst_db,
            "tttS": self.ttt_s,
            "capex": self.capex,
        }
        self.history.append({k: self.kpis[k] for k in (
            "t", "clock", "throughputGbps", "demandGbps", "satisfaction", "powerKw", "urllcSla", "embbSla",
            "activeUes", "cellsSleeping", "bitsPerJoule")})

    def _build_snapshot(self, ids, kinds, xy, headings, serving, sinr, thr, demand, states, cells) -> dict:
        cids = np.array([c.cid for c in cells] + [-1])
        app_idx = {a: i for i, a in enumerate(APP_NAMES)}
        return {
            "ues": {
                "id": ids,
                "x": np.round(xy[:, 0], 1).tolist(),
                "y": np.round(xy[:, 1], 1).tolist(),
                "k": [KIND_CODE[k] for k in kinds],
                "h": np.round(headings).astype(int).tolist(),
                "c": cids[serving].tolist(),
                "s": np.round(np.clip(sinr, -30, 60)).astype(int).tolist(),
                "t": np.round(thr, 1).tolist(),
                "d": np.round(demand, 1).tolist(),
                "a": [app_idx[s.session.app] if s.session.active else -1 for s in states],
                "v": [VEHICLE_TYPES.index(s.subtype) if s.kind == "vehicle" else
                      PERSONAS.index(s.subtype) if s.kind == "pedestrian" else 0 for s in states],
            },
            "apps": APP_NAMES,
            "signals": self.vehicles.signal_states(),
        }

    # ----------------------------------------------------------- forking
    def fork(self, seed: int | None = None) -> "Twin":
        """A headless copy of the whole world that can be run forward without touching this one.

        Forks taken from the same state with the same seed evolve identically, so a pair of
        forks that differ only by one action is a paired counterfactual (common random numbers).
        SUMO cannot be copied; forks of a SUMO twin continue on the built-in grid model.
        """
        with self.lock:
            memo = {id(self.lock): threading.RLock(), id(self.llm): self.llm, id(self.lab): None, id(self.missions): None, id(self.economy): None}
            if not isinstance(self.vehicles, GridVehicles):
                memo[id(self.vehicles)] = GridVehicles(self.world, self.seed)
            f = copy.deepcopy(self, memo)
        f.light = True
        f.lab = None
        f.missions = None
        f.economy = None
        if seed is not None:
            f.reseed(seed)
        return f

    def reseed(self, seed: int) -> None:
        ss = np.random.SeedSequence([self.seed, seed])
        rngs = [np.random.default_rng(s) for s in ss.spawn(5)]
        self.rng, self.traffic.rng, self.pedestrians.rng, self.vehicles.rng = rngs[:4]
        for a in self.agents:
            a.rng = rngs[4]

    @property
    def mobility_fidelity(self) -> float:
        return 1.0 if not isinstance(self.vehicles, GridVehicles) else 0.9

    # ------------------------------------------------------------ outputs
    def heatmap(self) -> dict:
        with self.lock:
            if self._heatmap and self._heatmap[0] == self.topology_version:
                return self._heatmap[1]
            n = int(self.world.width / HEATMAP_RES)
            g = (np.arange(n) + 0.5) * HEATMAP_RES
            gx, gy = np.meshgrid(g, g, indexing="ij")
            pts = np.stack([gx.ravel(), gy.ravel()], axis=1)
            kinds = np.array(["probe"] * len(pts), dtype=object)
            lr = self.radio.link_budget(self.cells, pts, kinds, np.ones(len(self.cells)) * 0.5)
            best = lr.serving
            sinr = np.where(best >= 0, lr.sinr_db[np.arange(len(pts)), np.maximum(best, 0)], -30) if len(self.cells) else np.full(len(pts), -30.0)
            boxes = self.world.building_boxes
            inside = np.zeros(len(pts), dtype=bool)
            for b in boxes:
                inside |= (pts[:, 0] >= b[0]) & (pts[:, 0] <= b[2]) & (pts[:, 1] >= b[1]) & (pts[:, 1] <= b[3])
            band = np.array([{"macro": 0, "small": 1, "subthz": 2}[c.ctype.key] for c in self.cells] + [-1])
            data = {
                "res": HEATMAP_RES,
                "n": n,
                "sinr": [None if inside[i] else int(round(float(v))) for i, v in enumerate(sinr)],
                "band": [int(v) for v in band[best]],
                "version": self.topology_version,
            }
            self._heatmap = (self.topology_version, data)
            return data

    def state(self) -> dict:
        with self.lock:
            return {
                "t": self.t,
                "clock": self.clock_str(),
                "hour": round(self.hour, 3),
                "speed": self.speed,
                "paused": self.paused,
                "intent": self.intent,
                "intents": {k: v["label"] for k, v in INTENTS.items()},
                "kpis": self.kpis,
                "cells": [c.to_json() for c in self.cells],
                "agents": [a.status() for a in self.agents],
                "decisions": [d.to_json() for d in list(self.decisions)[:60]],
                "scenarios": [{"name": s["name"], "label": SCENARIOS[s["name"]], "remaining": round(s["ends"] - self.t)}
                              for s in self.scenarios],
                "topologyVersion": self.topology_version,
                "mobilityEngine": f"{self.vehicles.engine_name} {getattr(self.vehicles, 'version', '')}".strip(),
                "profile": {"key": self.profile_key, **{k: v for k, v in self.profile.items() if k != "diurnal"}},
                "happiness": round(self.insights.happiness, 1),
                "zones": self.insights.zone_kpis,
                "alerts": self.insights.alerts_json(),
                "news": list(self.insights.news)[:20],
                "advisor": self.advisor.to_json(),
                "economy": self.economy.to_json() if self.economy else None,
                "lab": self.lab.summary() if self.lab else None,
                "mission": self.missions.to_json() if self.missions else None,
                **self._snapshot,
            }

    def history_json(self) -> list[dict]:
        with self.lock:
            return list(self.history)

    def static_info(self) -> dict:
        return {
            "world": self.world.to_json(),
            "cellTypes": {
                k: {"label": t.label, "band": t.band, "capex": t.capex, "radius": t.nominal_radius,
                    "bwMHz": t.bw_mhz, "fcGHz": t.fc_ghz}
                for k, t in CELL_TYPES.items()
            },
            "scenarios": SCENARIOS,
            "signals": self.vehicles.signals,
            "profiles": {k: {"label": v["label"], "description": v["description"]} for k, v in PROFILES.items()},
            "vehicleTypes": VEHICLE_TYPES,
            "personas": PERSONAS,
            "appLabels": APP_LABELS,
            "slices": list(SLICES),
            "clockScale": CLOCK_SCALE,
        }

    # ------------------------------------------------------------ controls
    def trigger(self, name: str) -> str:
        msg = self._trigger(name)
        self.insights.post(msg, "warn" if name in ("outage", "stadium", "rush_hour") else "info")
        return msg

    def _trigger(self, name: str) -> str:
        with self.lock:
            if name == "night":
                self.clock = (self.clock // 86400) * 86400 + 86400 + 3600
                return "Clock moved to 01:00"
            if name == "morning":
                self.clock = (self.clock // 86400) * 86400 + 86400 + 7.5 * 3600
                return "Clock moved to 07:30"
            if name == "stadium":
                z = self.world.zone("stadium")
                self.pedestrians.set_hotspot(z.center, radius=70, share=0.65)
                self.scenarios.append({"name": name, "ends": self.t + 300})
                return "Concert at the Arena: crowd arriving"
            if name == "rush_hour":
                self.scenarios.append({"name": name, "ends": self.t + 300})
                return "Rush hour started"
            if name == "outage":
                cands = [c for c in self.cells if c.active]
                if not cands:
                    raise ValueError("no active cell to fail")
                c = cands[int(self.rng.integers(len(cands)))]
                c.failed = True
                self.topology_version += 1
                return f"{c.name} lost power"
            raise ValueError("unknown scenario")

    def set_cell(self, cid: int, sleeping: bool | None = None, failed: bool | None = None) -> Cell:
        with self.lock:
            c = self.cell_by_id(cid)
            if c is None:
                raise KeyError(cid)
            if sleeping is not None:
                c.sleeping = sleeping
                c.sleep_since = self.t
            if failed is not None:
                c.failed = failed
                if not failed:
                    c.failed_for = 0
                    self.repairs.pop(cid, None)
            self.topology_version += 1
            return c

    def set_profile(self, key: str | None = None, **overrides) -> dict:
        with self.lock:
            if key is not None:
                if key not in PROFILES:
                    raise ValueError("unknown profile")
                self.profile_key = key
                self.profile = copy.deepcopy(PROFILES[key])
                self.insights.post(f"Traffic profile switched to {self.profile['label']}: {self.profile['description']}", "info")
            for k, v in overrides.items():
                if v is not None:
                    self.profile[k] = float(v)
            return self.profile

    def reset(self) -> None:
        with self.lock:
            self.vehicles.close()
            self._build()
            if self.lab is not None:
                self.lab.reset()

    def close(self) -> None:
        self.vehicles.close()
