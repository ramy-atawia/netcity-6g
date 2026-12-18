"""Decision policies compared on the outcome tables.

Every policy sees the same candidates, may reveal (candidate, seed) cells from the pool for one cost
unit each (a paired rollout), and must return one candidate or None (do nothing). Regret is measured
against held-out truth seeds.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from twin.lab import WorldModel

from .tables import POOL_SEEDS, best_truth, truth_of

NOISE0 = 3.0
FLAT_PRIOR = 1e4


@dataclass
class Outcome:
    choice: int | None
    cost: float
    regret: float
    harmful: bool
    chose: str


class Ledger:
    """Reveals pool cells in a fixed (per-repetition) seed order and counts the cost."""

    def __init__(self, table: dict, order: list[np.ndarray]):
        self.table, self.order = table, order
        self.seen: list[list[float]] = [[] for _ in table["candidates"]]
        self.cost = 0.0

    def n(self, i: int) -> int:
        return len(self.seen[i])

    def exhausted(self, i: int) -> bool:
        return self.n(i) >= len(POOL_SEEDS)

    def reveal(self, i: int) -> float:
        y = self.table["candidates"][i]["pool"][int(self.order[i][self.n(i)])]
        self.seen[i].append(y)
        self.cost += 1
        return y

    def mean(self, i: int) -> float:
        return float(np.mean(self.seen[i])) if self.seen[i] else 0.0


def fit_surrogate(train: list[dict]) -> WorldModel:
    wm = WorldModel()
    for t in train:
        for c in t["candidates"]:
            for y in c["pool"]:
                wm.observe(np.array(c["phi"]), y)
    return wm


def predict_all(wm: WorldModel, table: dict) -> tuple[np.ndarray, np.ndarray]:
    ps = [wm.predict(np.array(c["phi"])) for c in table["candidates"]]
    return np.array([p[0] for p in ps]), np.array([p[1] for p in ps])


def _score(table: dict, led: Ledger, choice: int | None) -> Outcome:
    truth = 0.0 if choice is None else truth_of(table["candidates"][choice])
    return Outcome(choice, led.cost, best_truth(table) - truth, truth < -0.5,
                   "nothing" if choice is None else table["candidates"][choice]["label"])


def _pick_by_mean(led: Ledger, means: np.ndarray) -> int | None:
    i = int(np.argmax(means))
    return i if means[i] > 0 else None


def surrogate_only(table, led, mu, sd, rng):
    return _score(table, led, _pick_by_mean(led, mu))


def always_high(table, led, mu, sd, rng):
    for i in range(len(table["candidates"])):
        while not led.exhausted(i):
            led.reveal(i)
    return _score(table, led, _pick_by_mean(led, np.array([led.mean(i) for i in range(len(table["candidates"]))])))


def funnel(frac: float):
    """Fixed funnel (the Telecom World Models style): everything once, the top share up to three seeds, the best up to four."""

    def run(table, led, mu, sd, rng):
        n = len(table["candidates"])
        for i in range(n):
            led.reveal(i)
        m = np.array([led.mean(i) for i in range(n)])
        keep = np.argsort(-m)[: max(1, math.ceil(n * frac))]
        for i in keep:
            while led.n(i) < 3:
                led.reveal(i)
        m = np.array([led.mean(i) for i in range(n)])
        top = int(np.argmax(np.where(np.isin(np.arange(n), keep), m, -np.inf)))
        while not led.exhausted(top):
            led.reveal(top)
        return _score(table, led, _pick_by_mean(led, np.array([led.mean(i) if led.n(i) else -1e9 for i in range(n)])))

    run.__name__ = f"funnel_{frac}"
    return run


def halving(table, led, mu, sd, rng):
    """Sequential halving best-arm identification without a prior."""
    n = len(table["candidates"])
    alive = list(range(n))
    for target in (1, 2, 3, 4):
        for i in alive:
            while led.n(i) < target:
                led.reveal(i)
        if target < 4 and len(alive) > 1:
            alive = sorted(alive, key=lambda i: -led.mean(i))[: max(1, len(alive) // 2)]
    return _score(table, led, _pick_by_mean(led, np.array([led.mean(i) if i in alive else -1e9 for i in range(n)])))


def random_budget(budget: int):
    def run(table, led, mu, sd, rng):
        n = len(table["candidates"])
        while led.cost < budget:
            open_ = [i for i in range(n) if not led.exhausted(i)]
            if not open_:
                break
            led.reveal(int(rng.choice(open_)))
        return _score(table, led, _pick_by_mean(led, np.array([led.mean(i) if led.n(i) else -1e9 for i in range(n)])))

    run.__name__ = f"random_{budget}"
    return run


def adaptive(z_stop: float, use_prior: bool = True, max_cost: float | None = None):
    """Decision-sensitive escalation: spend the next rollout on the candidate most likely to overturn the current choice."""

    def run(table, led, mu, sd, rng):
        n = len(table["candidates"])
        m0 = mu if use_prior else np.zeros(n)
        v0 = sd ** 2 if use_prior else np.full(n, FLAT_PRIOR)
        sigma2 = NOISE0 ** 2
        cap = max_cost if max_cost is not None else n * len(POOL_SEEDS)
        while led.cost < cap:
            pm, pv = np.empty(n), np.empty(n)
            for i in range(n):
                prec = 1 / v0[i] + led.n(i) / sigma2
                pm[i] = (m0[i] / v0[i] + sum(led.seen[i]) / sigma2) / prec
                pv[i] = 1 / prec
            lead = int(np.argmax(pm))
            lead_mean, lead_var = (pm[lead], pv[lead]) if pm[lead] > 0 else (0.0, 0.0)
            best_z, best_i = -np.inf, None
            for i in range(n):
                if led.exhausted(i):
                    continue
                if i == lead and pm[lead] > 0:
                    z = (0.0 - pm[i]) / math.sqrt(pv[i])
                elif pm[lead] > 0:
                    z = (pm[i] - lead_mean) / math.sqrt(pv[i] + lead_var)
                else:
                    z = (pm[i] - 0.0) / math.sqrt(pv[i])
                if z > best_z:
                    best_z, best_i = z, i
            if best_i is None or best_z < -z_stop:
                break
            led.reveal(best_i)
        final = np.array([
            ((m0[i] / v0[i] + sum(led.seen[i]) / sigma2) / (1 / v0[i] + led.n(i) / sigma2)) for i in range(n)])
        return _score(table, led, _pick_by_mean(led, final))

    run.__name__ = f"adaptive_z{z_stop}{'' if use_prior else '_noprior'}"
    return run


def oracle(table, led, mu, sd, rng):
    t = np.array([truth_of(c) for c in table["candidates"]])
    return _score(table, led, _pick_by_mean(led, t))


POLICIES = {
    "surrogate-only": surrogate_only,
    "always-high": always_high,
    **{f"funnel-{f}": funnel(f) for f in (0.15, 0.3, 0.5)},
    "sequential-halving": halving,
    **{f"random-{b}": random_budget(b) for b in (6, 12, 20, 30)},
    **{f"adaptive-z{z}": adaptive(z) for z in (0.5, 1.0, 1.5, 2.0, 3.0)},
    **{f"adaptive-noprior-z{z}": adaptive(z, use_prior=False) for z in (1.0, 2.0, 3.0)},
}


def run_e1(tables: list[dict], reps: int = 20, seed: int = 0) -> dict:
    rows: dict[str, list[dict]] = {k: [] for k in POLICIES}
    for ti, held in enumerate(tables):
        train = [t for t in tables if t["scenario"] != held["scenario"]]
        wm = fit_surrogate(train)
        mu, sd = predict_all(wm, held)
        for rep in range(reps):
            rng = np.random.default_rng([seed, ti, rep])
            order = [rng.permutation(len(POOL_SEEDS)) for _ in held["candidates"]]
            for name, pol in POLICIES.items():
                led = Ledger(held, order)
                o = pol(held, led, mu, sd, np.random.default_rng([seed, ti, rep, 1]))
                rows[name].append({"table": f"{held['scenario']}-{held['citySeed']}", "rep": rep, "cost": o.cost,
                                   "regret": o.regret, "harmful": o.harmful, "chose": o.chose})
    n_cand = float(np.mean([len(t["candidates"]) for t in tables]))
    summary = {}
    for name, rs in rows.items():
        # standard error over tables (reps of one table are not independent)
        per = {}
        for r in rs:
            per.setdefault(r["table"], []).append(r)
        reg = np.array([np.mean([x["regret"] for x in v]) for v in per.values()])
        cst = np.array([np.mean([x["cost"] for x in v]) for v in per.values()])
        summary[name] = {"cost": float(cst.mean()), "regret": float(reg.mean()), "regretSE": float(reg.std(ddof=1) / math.sqrt(len(reg))),
                         "harmRate": float(np.mean([r["harmful"] for r in rs])), "tables": len(per)}
    return {"nCandidates": n_cand, "reps": reps, "summary": summary,
            "oracleRegret": float(np.mean([r["regret"] for r in rows.get("oracle", [])] or [0.0]))}
