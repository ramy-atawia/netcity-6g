"""Planner comparison: which experiments should the lab run next?

A planner sees the problem, the hypotheses and the candidates (with the world model's prediction) and
names up to three candidates to simulate. Those get all four pool seeds, then the best one with a positive
mean is chosen. Compared by regret against held-out truth, at the same cost for every planner (<= 12 rollouts).
"""

from __future__ import annotations

import json
import math
import time
import urllib.request

import numpy as np

from .policies import fit_surrogate, predict_all
from .tables import POOL_SEEDS, best_truth, truth_of

OLLAMA = "http://127.0.0.1:11434"
PICKS = 3
SYSTEM = (
    "You are the experiment planner of a 6G network digital twin. The lab can only test the listed candidate "
    "actions (by id); a deterministic engine runs the simulations and decides what may touch the live network. "
    "Pick at most 3 candidate ids whose experiments would most reduce uncertainty about the cause of the problem "
    "or most likely fix it, preferring hypotheses that are still untested. Reply as JSON only."
)
SCHEMA = {"type": "object", "properties": {"hypothesis": {"type": "string"},
          "experiments": {"type": "array", "maxItems": PICKS, "items": {
              "type": "object", "properties": {"id": {"type": "integer"}, "why": {"type": "string"}}, "required": ["id", "why"]}}},
          "required": ["hypothesis", "experiments"]}


def context(table: dict, mu: np.ndarray, sd: np.ndarray, order: list[int]) -> str:
    lines = [f"Open investigation: {table['problem']}."]
    lines += [f"Hypothesis [{h['key']}] {h['label']}: untested." for h in table["hypotheses"]]
    for i in order:
        c = table["candidates"][i]
        lines.append(f"Candidate id={c['id']} \"{c['label']}\" hypothesis={c['hypothesis']} status=queued "
                     f"objective {mu[i]:+.1f}±{sd[i]:.1f} from surrogate, capex ${c['capex']}.")
    return "\n".join(lines)


def ask_ollama(model: str, text: str, timeout: float = 240) -> tuple[list[int], float, str]:
    body = {"model": model, "stream": False, "think": False, "format": SCHEMA,
            "options": {"temperature": 0, "num_predict": 400, "num_ctx": 4096},
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}]}
    req = urllib.request.Request(f"{OLLAMA}/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            content = json.loads(r.read())["message"]["content"]
        data = json.loads(content)
        ids = [int(e["id"]) for e in data.get("experiments", []) if isinstance(e.get("id"), int)]
        return ids, time.time() - t0, ""
    except Exception as exc:  # noqa: BLE001 - any failure is an invalid plan
        return [], time.time() - t0, f"{type(exc).__name__}: {exc}"[:120]


def evaluate(table: dict, picks: list[int], order: list[np.ndarray]) -> dict:
    ids = {c["id"]: i for i, c in enumerate(table["candidates"])}
    chosen = list(dict.fromkeys(ids[p] for p in picks if p in ids))[:PICKS]
    best_i, best_m = None, 0.0
    for i in chosen:
        m = float(np.mean([table["candidates"][i]["pool"][int(k)] for k in order[i]]))
        if m > best_m:
            best_i, best_m = i, m
    truth = 0.0 if best_i is None else truth_of(table["candidates"][best_i])
    top = int(np.argmax([truth_of(c) for c in table["candidates"]]))
    return {"regret": best_truth(table) - truth, "valid": len(chosen), "hitBest": top in chosen,
            "goodPicks": sum(truth_of(table["candidates"][i]) > 0.5 for i in chosen), "cost": len(chosen) * len(POOL_SEEDS)}


def run_planners(tables: list[dict], models: list[str], orderings: int = 2, seed: int = 0, verbose: bool = True) -> dict:
    results: dict[str, list[dict]] = {}
    for ti, held in enumerate(tables):
        train = [t for t in tables if t["scenario"] != held["scenario"]]
        mu, sd = predict_all(fit_surrogate(train), held)
        n = len(held["candidates"])
        truth = np.array([truth_of(c) for c in held["candidates"]])
        for o in range(orderings):
            rng = np.random.default_rng([seed, ti, o])
            order = [np.arange(len(POOL_SEEDS)) for _ in range(n)]
            shown = [int(i) for i in rng.permutation(n)]
            ids = [held["candidates"][i]["id"] for i in range(n)]
            base = {
                "random-3": [ids[i] for i in rng.choice(n, size=min(PICKS, n), replace=False)],
                "surrogate-top-3": [ids[i] for i in np.argsort(-(mu + 0.5 * sd))[:PICKS]],
                "oracle-top-3": [ids[i] for i in np.argsort(-truth)[:PICKS]],
            }
            for name, picks in base.items():
                results.setdefault(name, []).append({"table": ti, **evaluate(held, picks, order), "seconds": 0.0, "error": ""})
            text = context(held, mu, sd, shown)
            for m in models:
                picks, secs, err = ask_ollama(m, text)
                r = {"table": ti, **evaluate(held, picks, order), "seconds": secs, "error": err}
                results.setdefault(m, []).append(r)
                if verbose:
                    print(f"{held['scenario']}-{held['citySeed']} #{o} {m}: picks={picks} regret={r['regret']:.1f} {secs:.0f}s {err}", flush=True)
    summary = {}
    for name, rs in results.items():
        summary[name] = {"regret": float(np.mean([r["regret"] for r in rs])),
                         "regretSE": float(np.std([r["regret"] for r in rs], ddof=1) / math.sqrt(len(rs))) if len(rs) > 1 else None,
                         "hitBest": float(np.mean([r["hitBest"] for r in rs])),
                         "goodPicks": float(np.mean([r["goodPicks"] for r in rs])),
                         "validPicks": float(np.mean([r["valid"] for r in rs])),
                         "invalidPlans": float(np.mean([r["valid"] == 0 for r in rs])),
                         "secondsPerPlan": float(np.mean([r["seconds"] for r in rs])), "plans": len(rs)}
    return {"summary": summary, "raw": results}
