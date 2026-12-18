"""Cross-fidelity falsification: hunt for scenarios in which a chosen action breaks a service property.

The property is a robustness margin on the forked world's KPIs (positive = holds, negative = violated).
Search is cheap and wide: short single-seed rollouts, guided by robustness (local search around the least
robust scenarios found so far). Only the most promising scenarios are confirmed with a long multi-seed
rollout, so low-fidelity artefacts are told apart from real counterexamples.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Iterator

import numpy as np

from .actions import apply_action

if TYPE_CHECKING:
    from .engine import Twin

PROP_URLLC = 0.85
PROP_EMBB = 0.80
LOW_HORIZON, LOW_WARMUP = 8, 3
HIGH_HORIZON, HIGH_WARMUP, HIGH_SEEDS = 25, 5, (21, 22, 23)
MAX_FAIL_RANK = 2


@dataclass(frozen=True)
class Scenario:
    surge: float = 1.0        # multiplier on vehicle and pedestrian density
    fail_rank: int = -1       # -1 none, k = fail the k-th busiest macro
    crowd: bool = False       # arena concert crowd
    storm: bool = False       # rush hour plus aggressive handover settings

    def label(self) -> str:
        parts = [f"+{(self.surge - 1) * 100:.0f}% traffic"] if self.surge > 1.02 else []
        if self.fail_rank >= 0:
            parts.append(f"busiest macro #{self.fail_rank + 1} fails")
        if self.crowd:
            parts.append("arena crowd")
        if self.storm:
            parts.append("handover storm")
        return ", ".join(parts) or "baseline"

    def to_json(self) -> dict:
        return {**asdict(self), "label": self.label()}


HAND_PICKED = [Scenario(surge=1.4), Scenario(fail_rank=0), Scenario(crowd=True), Scenario(storm=True)]


def sample(rng: np.random.Generator) -> Scenario:
    return Scenario(surge=float(rng.uniform(1.0, 1.8)), fail_rank=int(rng.integers(-1, MAX_FAIL_RANK + 1)),
                    crowd=bool(rng.random() < 0.4), storm=bool(rng.random() < 0.3))


def mutate(sc: Scenario, rng: np.random.Generator) -> Scenario:
    k = rng.integers(4)
    if k == 0:
        return Scenario(float(np.clip(sc.surge + rng.normal(0, 0.15), 1.0, 1.8)), sc.fail_rank, sc.crowd, sc.storm)
    if k == 1:
        return Scenario(sc.surge, int(rng.integers(-1, MAX_FAIL_RANK + 1)), sc.crowd, sc.storm)
    if k == 2:
        return Scenario(sc.surge, sc.fail_rank, not sc.crowd, sc.storm)
    return Scenario(sc.surge, sc.fail_rank, sc.crowd, not sc.storm)


def apply_scenario(f: "Twin", sc: Scenario) -> None:
    if sc.surge > 1.0:
        f.profile["vehicleDensity"] *= sc.surge
        f.profile["pedDensity"] *= sc.surge
    if sc.fail_rank >= 0:
        macros = sorted((c for c in f.cells if c.ctype.key == "macro" and c.active), key=lambda c: -c.prb_util)
        if sc.fail_rank < len(macros):
            macros[sc.fail_rank].failed = True
            f.topology_version += 1
    if sc.crowd:
        f._trigger("stadium")
    if sc.storm:
        f._trigger("rush_hour")
        f.hyst_db, f.ttt_s = 0.5, 0.5


def margin(kpis: dict) -> float:
    return min(kpis["urllcSla"] - PROP_URLLC, kpis["embbSla"] - PROP_EMBB)


def rollout(anchor: "Twin", action: dict | None, sc: Scenario, seed: int, horizon: int, warmup: int) -> Iterator[float | None]:
    """Yields None after each tick, then the robustness (margin of the window-average KPIs) as the last value."""
    f = anchor.fork(seed)
    apply_scenario(f, sc)
    if action is not None:
        apply_action(f, action)
    u: list[float] = []
    e: list[float] = []
    for i in range(horizon):
        f.tick()
        if i >= warmup:
            u.append(f.kpis["urllcSla"])
            e.append(f.kpis["embbSla"])
        yield None
    yield margin({"urllcSla": float(np.mean(u)), "embbSla": float(np.mean(e))})


def _run(gen: Iterator[float | None]) -> float:
    v = None
    for v in gen:
        pass
    return float(v)


def robustness_low(anchor, action, sc, seed=1) -> float:
    return _run(rollout(anchor, action, sc, seed, LOW_HORIZON, LOW_WARMUP))


def robustness_high(anchor, action, sc, seeds=HIGH_SEEDS) -> float:
    """Mean over seeds of the worst margin: a violation must persist across seeds to count."""
    return float(np.mean([_run(rollout(anchor, action, sc, s, HIGH_HORIZON, HIGH_WARMUP)) for s in seeds]))


def search(anchor: "Twin", action: dict | None, rng: np.random.Generator, n_low: int = 24, confirm: int = 3) -> Iterator[dict]:
    """Generator for the lab's job queue: yields progress dicts, the last one carries the result."""
    pool: list[tuple[float, Scenario]] = []
    total = n_low + confirm * len(HIGH_SEEDS) * HIGH_HORIZON / LOW_HORIZON
    done = 0.0
    seen: set[Scenario] = set()
    for i in range(n_low):
        if len(pool) >= 6 and rng.random() < 0.7:
            parents = sorted(pool, key=lambda p: p[0])[:3]
            sc = mutate(parents[int(rng.integers(len(parents)))][1], rng)
        else:
            sc = sample(rng)
        if sc in seen:
            sc = sample(rng)
        seen.add(sc)
        rob = None
        for rob in rollout(anchor, action, sc, 1, LOW_HORIZON, LOW_WARMUP):
            yield {"progress": min(0.99, done / total)}
            done += 1 / LOW_HORIZON
        pool.append((float(rob), sc))
    shortlist = sorted(pool, key=lambda p: p[0])[:confirm]
    confirmed = []
    for low, sc in shortlist:
        vals = []
        for s in HIGH_SEEDS:
            v = None
            for v in rollout(anchor, action, sc, s, HIGH_HORIZON, HIGH_WARMUP):
                yield {"progress": min(0.99, done / total)}
                done += 1 / LOW_HORIZON
            vals.append(float(v))
        high = float(np.mean(vals))
        confirmed.append({"scenario": sc.to_json(), "low": round(low, 3), "high": round(high, 3), "confirmed": high < 0,
                          "lowFlagged": low < 0})
    confirmed.sort(key=lambda r: r["high"])
    yield {"progress": 1.0, "done": True, "result": {
        "explored": len(pool), "lowFlagged": sum(p[0] < 0 for p in pool), "confirmed": confirmed,
        "worst": confirmed[0] if confirmed else None,
        "property": f"URLLC SLA ≥ {PROP_URLLC:.0%} and eMBB SLA ≥ {PROP_EMBB:.0%} on average over the window"}}
