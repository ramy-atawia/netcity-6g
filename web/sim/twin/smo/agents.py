"""O-RAN SMO automation: rApps on the Non-RT RIC and xApps on the Near-RT RIC.

Each agent observes KPMs the twin exposes (E2 / O1 style), decides, and acts
on the RAN through the same interfaces a real deployment would use:

* A1  - policies from the SMO/Non-RT RIC to the Near-RT RIC (operator intent)
* E2  - near-real-time control (CIO, slice PRB quotas)
* O1  - configuration and fault management (cell sleep, tx power, alarms)
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from ..engine import Twin

INTENTS = {
    "balanced": {"w_energy": 1.0, "w_perf": 1.0, "urllc_target_ms": 5.0, "label": "Balanced"},
    "green": {"w_energy": 1.8, "w_perf": 0.6, "urllc_target_ms": 8.0, "label": "Energy first"},
    "performance": {"w_energy": 0.3, "w_perf": 2.0, "urllc_target_ms": 3.0, "label": "Max performance"},
}


@dataclass
class Decision:
    t: float
    clock: str
    agent: str
    ric: str
    interface: str
    target: str
    action: str
    reason: str
    reward: float | None = None

    def to_json(self) -> dict:
        d = asdict(self)
        if d["reward"] is not None:
            d["reward"] = round(d["reward"], 3)
        return d


class Agent:
    key = "agent"
    name = "Agent"
    ric = "Near-RT RIC"
    kind = "xApp"
    interface = "E2"
    period = 5.0
    description = ""
    algorithm = ""

    def __init__(self, rng: np.random.Generator):
        self.rng = rng
        self.enabled = True
        self.last_run = -1e9
        self.decisions = 0
        self.reward_ema: float | None = None

    def due(self, t: float) -> bool:
        return self.enabled and t - self.last_run >= self.period

    def _reward(self, r: float) -> None:
        self.reward_ema = r if self.reward_ema is None else 0.9 * self.reward_ema + 0.1 * r

    def decide(self, twin: "Twin") -> list[Decision]:
        raise NotImplementedError

    def dec(self, twin: "Twin", target: str, action: str, reason: str, reward: float | None = None,
            interface: str | None = None) -> Decision:
        self.decisions += 1
        return Decision(twin.t, twin.clock_str(), self.name, self.ric, interface or self.interface,
                        target, action, reason, reward)

    def status(self) -> dict:
        return {
            "key": self.key,
            "name": self.name,
            "ric": self.ric,
            "kind": self.kind,
            "interface": self.interface,
            "enabled": self.enabled,
            "description": self.description,
            "algorithm": self.algorithm,
            "decisions": self.decisions,
            "reward": None if self.reward_ema is None else round(self.reward_ema, 3),
        }


class EnergySaverRApp(Agent):
    key = "energy"
    name = "Energy Saver"
    ric = "Non-RT RIC"
    kind = "rApp"
    interface = "O1"
    period = 15.0
    description = "Puts capacity cells to sleep when traffic is low and wakes them ahead of demand."
    algorithm = "Tabular Q-learning with a safety shield (state: local demand, macro headroom, sleep state)"

    def __init__(self, rng):
        super().__init__(rng)
        self.q: dict[tuple, np.ndarray] = {}
        self.pending: dict[int, tuple[tuple, int]] = {}
        self.alpha, self.gamma, self.eps = 0.3, 0.5, 0.05

    def _state(self, twin: "Twin", cell) -> tuple:
        demand = twin.demand_near(cell) / cell.capacity_mbps()
        d_b = int(np.digitize(demand, [0.03, 0.1, 0.25, 0.5]))
        macro_util = twin.covering_macro_util(cell)
        m_b = int(np.digitize(macro_util, [0.55, 0.85]))
        return (cell.ctype.key, cell.sleeping, d_b, m_b)

    def _q(self, s: tuple) -> np.ndarray:
        if s not in self.q:
            _, sleeping, d_b, m_b = s
            prior = np.array([0.2, 0.0])
            if not sleeping and d_b == 0 and m_b < 2:
                prior[1] = 0.5
            if sleeping and (d_b >= 2 or m_b == 2):
                prior[1] = 0.6
            self.q[s] = prior
        return self.q[s]

    def _cell_reward(self, twin: "Twin", cell) -> float:
        w = twin.intent_weights()
        energy = cell.power_w / (cell.ctype.p0_w + cell.ctype.dp * cell.ctype.pmax_w)
        unserved = twin.unserved_near(cell)
        return -w["w_energy"] * energy - w["w_perf"] * 3.0 * unserved

    def decide(self, twin: "Twin") -> list[Decision]:
        out = []
        rewards = []
        for cell in twin.cells:
            if cell.ctype.key == "macro" or cell.failed:
                continue
            s = self._state(twin, cell)
            if cell.cid in self.pending:
                ps, pa = self.pending[cell.cid]
                r = self._cell_reward(twin, cell)
                rewards.append(r)
                q = self._q(ps)
                q[pa] += self.alpha * (r + self.gamma * self._q(s).max() - q[pa])
            qs = self._q(s)
            a = int(self.rng.integers(2)) if self.rng.random() < self.eps else int(np.argmax(qs))
            if a == 1 and twin.t - cell.sleep_since < 45:
                a = 0
            # safety shield: never let exploration or a mis-learned Q-value strand busy users
            if a == 1 and not cell.sleeping and (s[2] >= 2 or s[3] == 2):
                a = 0
            self.pending[cell.cid] = (s, a)
            if a == 1:
                cell.sleeping = not cell.sleeping
                cell.sleep_since = twin.t
                verb = "Sleep" if cell.sleeping else "Wake"
                why = (f"local demand bucket {s[2]}/4, macro load bucket {s[3]}/2; "
                       f"Q(keep)={qs[0]:.2f} Q(toggle)={qs[1]:.2f}")
                out.append(self.dec(twin, cell.name, f"{verb} cell", why,
                                    reward=rewards[-1] if rewards else None))
        if rewards:
            self._reward(float(np.mean(rewards)))
        return out


class LoadBalancerXApp(Agent):
    key = "mlb"
    name = "Load Balancer"
    period = 4.0
    description = "Shifts users off congested cells by tuning Cell Individual Offsets (CIO)."
    algorithm = "Epsilon-greedy multi-armed bandit over CIO step sizes"

    ARMS = (1.0, 2.0, 3.0)

    def __init__(self, rng):
        super().__init__(rng)
        self.value = np.zeros(len(self.ARMS))
        self.count = np.zeros(len(self.ARMS))
        self.pending: list[tuple[int, int, float]] = []

    def decide(self, twin: "Twin") -> list[Decision]:
        out = []
        by_id = {c.cid: c for c in twin.cells}
        for cid, arm, before in self.pending:
            c = by_id.get(cid)
            if c is None:
                continue
            r = before - c.prb_util
            self.count[arm] += 1
            self.value[arm] += (r - self.value[arm]) / self.count[arm]
            self._reward(r)
        self.pending = []
        hi = 0.9 if twin.intent == "green" else 0.82
        for cell in twin.cells:
            if not cell.active:
                continue
            if cell.prb_util > hi and cell.n_ues > 2:
                neigh = [n for n in twin.neighbours(cell) if n.active and n.prb_util < 0.6]
                if not neigh:
                    continue
                arm = int(self.rng.integers(len(self.ARMS))) if self.rng.random() < 0.15 else int(np.argmax(self.value))
                step = self.ARMS[arm]
                if cell.cio_db <= -8:
                    continue
                cell.cio_db = max(-8.0, cell.cio_db - step)
                for n in neigh[:2]:
                    n.cio_db = min(6.0, n.cio_db + step / 2)
                self.pending.append((cell.cid, arm, cell.prb_util))
                out.append(self.dec(
                    twin, cell.name, f"CIO {-step:+.0f} dB (now {cell.cio_db:+.0f})",
                    f"PRB util {cell.prb_util:.0%}; offloading to {', '.join(n.name for n in neigh[:2])}"))
            elif cell.prb_util < 0.45 and abs(cell.cio_db) > 0.1:
                cell.cio_db -= np.sign(cell.cio_db) * min(1.0, abs(cell.cio_db))
        return out


class SliceAssuranceXApp(Agent):
    key = "slicing"
    name = "Slice Assurance"
    period = 2.0
    description = "Re-partitions PRBs between eMBB, URLLC and mMTC slices to keep SLAs."
    algorithm = "Feedback controller on URLLC latency and slice utilisation (A1 target)"

    def decide(self, twin: "Twin") -> list[Decision]:
        out = []
        target = twin.intent_weights()["urllc_target_ms"]
        for cell in twin.cells:
            if not cell.active:
                continue
            sh = cell.slice_share
            u = cell.slice_util
            before = dict(sh)
            if (cell.urllc_latency_ms > target and u["URLLC"] > 0.5) or u["URLLC"] > 0.8:
                delta = min(0.05, sh["eMBB"] - 0.3)
                if delta > 0 and sh["URLLC"] < 0.5:
                    sh["URLLC"] += delta
                    sh["eMBB"] -= delta
            elif u["URLLC"] < 0.25 and sh["URLLC"] > 0.08 and u["eMBB"] > 0.9:
                sh["URLLC"] -= 0.03
                sh["eMBB"] += 0.03
            if u["mMTC"] > 0.85 and sh["mMTC"] < 0.2:
                sh["mMTC"] += 0.02
                sh["eMBB"] -= 0.02
            elif u["mMTC"] < 0.2 and sh["mMTC"] > 0.04:
                sh["mMTC"] -= 0.01
                sh["eMBB"] += 0.01
            if abs(sh["URLLC"] - before["URLLC"]) > 0.02:
                r = -max(0.0, cell.urllc_latency_ms - target)
                self._reward(r)
                out.append(self.dec(
                    twin, cell.name,
                    f"URLLC {before['URLLC']:.0%}→{sh['URLLC']:.0%}, eMBB {sh['eMBB']:.0%}",
                    f"URLLC latency {cell.urllc_latency_ms:.1f} ms vs target {target:.0f} ms; "
                    f"URLLC util {u['URLLC']:.0%}, eMBB util {u['eMBB']:.0%}", reward=r))
        return out


class MobilityRobustnessXApp(Agent):
    key = "mro"
    name = "Mobility Robustness"
    period = 10.0
    description = "Tunes handover hysteresis and time-to-trigger against ping-pongs and radio link failures."
    algorithm = "Rule-based MRO per 3GPP TS 32.500 SON"

    def decide(self, twin: "Twin") -> list[Decision]:
        ho, pp, rlf = twin.window_counters()
        if ho + rlf < 3:
            return []
        pp_rate = pp / max(ho, 1)
        rlf_rate = rlf / max(ho + rlf, 1)
        self._reward(-(pp_rate + rlf_rate))
        old = (twin.hyst_db, twin.ttt_s)
        if pp_rate > 0.15 and twin.hyst_db < 5:
            twin.hyst_db += 0.5
            twin.ttt_s = min(4.0, twin.ttt_s + 1)
        elif rlf_rate > 0.1 and pp_rate < 0.08 and twin.hyst_db > 1:
            twin.hyst_db -= 0.5
            twin.ttt_s = max(1.0, twin.ttt_s - 1)
        if old != (twin.hyst_db, twin.ttt_s):
            return [self.dec(twin, "All cells", f"Hysteresis {twin.hyst_db:.1f} dB, TTT {twin.ttt_s:.0f} s",
                             f"ping-pong {pp_rate:.0%}, RLF {rlf_rate:.0%} over last window",
                             reward=-(pp_rate + rlf_rate))]
        return []


class SelfHealingRApp(Agent):
    key = "healing"
    name = "Self-Healing"
    ric = "Non-RT RIC"
    kind = "rApp"
    interface = "O1"
    period = 3.0
    description = "Detects cell outages, compensates with neighbour power/CIO and dispatches a field crew."
    algorithm = "Cell Outage Detection & Compensation (KPI anomaly + neighbour boost)"

    def __init__(self, rng):
        super().__init__(rng)
        self.handled: dict[int, list[int]] = {}

    def decide(self, twin: "Twin") -> list[Decision]:
        out = []
        by_id = {c.cid: c for c in twin.cells}
        for cell in twin.cells:
            if cell.failed and cell.failed_for > 5 and cell.cid not in self.handled:
                neigh = [n for n in twin.neighbours(cell, factor=2.2) if n.active][:3]
                for n in neigh:
                    n.tx_boost_db = min(6.0, n.tx_boost_db + 3.0)
                    n.cio_db = min(6.0, n.cio_db + 2.0)
                self.handled[cell.cid] = [n.cid for n in neigh]
                twin.schedule_repair(cell.cid, 90)
                out.append(self.dec(twin, cell.name, "Outage compensated, crew dispatched (ETA 90 s)",
                                    f"zero traffic and heartbeat lost for {cell.failed_for:.0f} s; boosted "
                                    f"{', '.join(n.name for n in neigh) or 'no neighbours'} by +3 dB"))
        for cid, neigh in list(self.handled.items()):
            c = by_id.get(cid)
            if c is None or not c.failed:
                for nid in neigh:
                    n = by_id.get(nid)
                    if n:
                        n.tx_boost_db = max(0.0, n.tx_boost_db - 3.0)
                        n.cio_db = max(0.0, n.cio_db - 2.0)
                del self.handled[cid]
                if c is not None:
                    out.append(self.dec(twin, c.name, "Cell restored, compensation rolled back",
                                        "heartbeat recovered after repair"))
        return out


def make_agents(seed: int = 9) -> list[Agent]:
    rng = np.random.default_rng(seed)
    return [
        EnergySaverRApp(rng),
        SelfHealingRApp(rng),
        LoadBalancerXApp(rng),
        SliceAssuranceXApp(rng),
        MobilityRobustnessXApp(rng),
    ]


__all__ = ["Agent", "Decision", "INTENTS", "make_agents"]
