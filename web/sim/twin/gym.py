"""TwinGym: the experiment primitives as a Python API for agents and notebooks.

    from twin.gym import TwinGym
    env = TwinGym(seed=7)
    env.step(60)
    obs = env.observe()
    for cand in env.candidate_actions():
        print(cand["label"], cand["objective"])
    result = env.simulate({"type": "set_intent", "intent": "performance"}, level="ensemble")
    check = env.verify({"type": "set_intent", "intent": "performance"})
    env.act({"type": "set_intent", "intent": "performance"})   # refused below the trust boundary
    rows = env.dataset()                                      # (state, action, outcome) records

Primitives: observe, candidate_actions, simulate, verify, act, step, fork, snapshots, rollback, dataset.
"""

from __future__ import annotations

from .engine import Twin
from .lab import LEVELS, Lab


class TwinGym:
    def __init__(self, seed: int = 7, use_sumo: bool = False, twin: Twin | None = None):
        self.twin = twin or Twin(seed=seed, use_sumo=use_sumo)
        if self.twin.lab is None:
            Lab(self.twin)
        self.lab: Lab = self.twin.lab
        self.lab.enabled = False  # experiments run only when the agent asks

    # -------------------------------------------------------------- observe
    def observe(self) -> dict:
        tw = self.twin
        return {
            "t": tw.t, "clock": tw.clock_str(), "intent": tw.intent, "kpis": dict(tw.kpis),
            "zones": tw.insights.zone_kpis, "alerts": tw.insights.alerts_json(),
            "cells": [c.to_json() for c in tw.cells],
        }

    def candidate_actions(self) -> list[dict]:
        """Ask the lab to (re)generate hypotheses and candidates for the current state."""
        self.lab.last_investigate = -1e9
        with self.twin.lock:
            self.lab._housekeep()
            self.lab._investigate()
        return [c.to_json() for c in self.lab.candidates.values()]

    # -------------------------------------------------------------- experiment
    def _candidate(self, action: dict):
        return self.lab.propose(action, action.get("label", action["type"]), "agent")

    def simulate(self, action: dict, level: str = "ensemble") -> dict:
        if level not in LEVELS[1:]:
            raise ValueError(f"level must be one of {LEVELS[1:]}")
        c = self._candidate(action)
        if c is None:
            raise ValueError("action does not apply to the current state")
        for _ in self.lab._run_candidate(c, level):
            pass
        return c.to_json()

    def verify(self, action: dict) -> dict:
        """Run the adversarial stress battery (runs the ensemble first if it has not been run)."""
        c = self._candidate(action)
        if c is None:
            raise ValueError("action does not apply to the current state")
        if "ensemble" not in c.results:
            self.simulate(action, "ensemble")
        for _ in self.lab._run_candidate(c, "stress"):
            pass
        return c.results["stress"]

    def act(self, action: dict, override: bool = False) -> dict:
        c = self._candidate(action)
        if c is None:
            raise ValueError("action does not apply to the current state")
        return self.lab.apply_candidate(c.id, override=override)

    # -------------------------------------------------------------- time
    def step(self, n: int = 1) -> dict:
        for _ in range(n):
            self.twin.tick()
            self.lab._snapshot_timeline()
        return dict(self.twin.kpis)

    def fork(self, seed: int | None = None) -> "TwinGym":
        f = self.twin.fork(seed)
        f.light = False
        return TwinGym(twin=f)

    def snapshots(self) -> list[dict]:
        return [{"index": i, "t": s["t"], "clock": s["clock"], "kpis": s["kpis"]} for i, s in enumerate(self.lab.timeline)]

    def rollback(self, index: int) -> "TwinGym":
        """A new environment that starts from an earlier snapshot (the current one is untouched)."""
        snap = list(self.lab.timeline)[index]
        f = snap["fork"].fork()
        f.light = False
        return TwinGym(twin=f)

    def dataset(self) -> list[dict]:
        return list(self.lab.records)
