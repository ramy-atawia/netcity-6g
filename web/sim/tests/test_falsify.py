import numpy as np

from twin import falsify as F
from twin.engine import Twin


def _anchor():
    tw = Twin(seed=7, use_sumo=False)
    tw.lab.enabled = False
    for _ in range(12):
        tw.tick()
    return tw


def test_scenario_search_is_deterministic_and_reports_a_worst_case(monkeypatch):
    monkeypatch.setattr(F, "LOW_HORIZON", 5)
    monkeypatch.setattr(F, "HIGH_HORIZON", 7)
    monkeypatch.setattr(F, "HIGH_SEEDS", (21,))
    anchor = _anchor()

    def run():
        res = None
        for step in F.search(anchor, None, np.random.default_rng(3), n_low=4, confirm=2):
            res = step.get("result", res)
        return res

    a, b = run(), run()
    assert a == b
    assert a["explored"] == 4 and len(a["confirmed"]) == 2
    assert a["worst"]["high"] == min(r["high"] for r in a["confirmed"])


def test_lab_falsify_job_stores_result(monkeypatch):
    monkeypatch.setattr(F, "LOW_HORIZON", 4)
    monkeypatch.setattr(F, "HIGH_HORIZON", 6)
    monkeypatch.setattr(F, "HIGH_SEEDS", (21,))
    monkeypatch.setattr(F, "HIGH_WARMUP", 2)
    monkeypatch.setattr(F, "LOW_WARMUP", 1)
    tw = Twin(seed=7, use_sumo=False)
    for _ in range(45):
        tw.tick()
    lab = tw.lab
    lab.drain(max_steps=200)
    c = next(iter(lab.candidates.values()))
    assert lab.falsify(c.id)["falsify"]["status"] == "queued"
    lab.drain(max_steps=4000)
    out = c.to_json()["falsify"]
    assert out["status"] == "done" and out["worst"] is not None and "property" in out
