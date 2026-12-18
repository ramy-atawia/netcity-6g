from twin.actions import apply_action
from twin.engine import Twin


def test_fork_is_an_exact_counterfactual():
    tw = Twin(seed=11, use_sumo=False)
    for _ in range(10):
        tw.tick()
    a, b = tw.fork(seed=1), tw.fork(seed=1)
    for _ in range(8):
        a.tick()
        b.tick()
    assert a.kpis == b.kpis
    c = tw.fork(seed=1)
    apply_action(c, {"type": "set_intent", "intent": "performance"})
    for _ in range(8):
        c.tick()
    assert c.intent == "performance" and tw.intent == "balanced"


def test_lab_climbs_the_ladder_and_learns():
    tw = Twin(seed=4, use_sumo=False)
    for _ in range(20):
        tw.tick()
    tw.trigger("stadium")
    for _ in range(40):
        tw.tick()
    lab = tw.lab
    lab.drain(max_steps=2000)
    cands = list(lab.candidates.values())
    assert any("ensemble" in c.results for c in cands)
    assert lab.world_model.samples if hasattr(lab.world_model, "samples") else len(lab.world_model.X) > 0
    decided = [c for c in cands if c.status in ("cleared", "rejected", "inconclusive")]
    assert decided
    for c in cands:
        if c.status == "cleared":
            assert c.confidence["overall"] >= c.required
            if c.needs_stress:
                assert c.results["stress"]["passRate"] >= 0.75


def test_time_travel_replay_is_deterministic():
    tw = Twin(seed=2, use_sumo=False)
    for _ in range(40):
        tw.tick()
        tw.lab.work(0.0)
    assert tw.lab.timeline
    bid = tw.lab.branch(0, None, "replay", horizon=10)
    for _ in range(15):
        tw.tick()
    b = next(b for b in tw.lab.branches if b["id"] == bid)
    for _ in range(200):
        if b["status"] == "done":
            break
        tw.lab.work(1.0)
    assert b["status"] == "done" and b["replayMatches"]


def test_gym_primitives():
    from twin.gym import TwinGym

    env = TwinGym(seed=3)
    env.step(45)
    assert env.observe()["kpis"]
    assert env.candidate_actions() is not None
    act = {"type": "set_intent", "intent": "performance"}
    res = env.simulate(act, level="rollout")
    assert "rollout" in res["levels"]
    assert len(env.dataset()) == 1
    branch = env.rollback(0)
    assert branch.twin.t < env.twin.t
    import pytest
    if res["status"] != "cleared":
        with pytest.raises(ValueError):
            env.act(act)
    env.act(act, override=True)
    assert env.twin.intent == "performance"


def test_energy_actions_are_judged_after_reattachment():
    from twin.lab import HORIZON, SLOW_HORIZON

    tw = Twin(seed=7, use_sumo=False)
    tw.clock = (tw.clock // 86400) * 86400 + 3 * 3600
    for _ in range(15):
        tw.tick()
    lab = tw.lab
    lab._investigate()
    energy = next(h for h in lab.investigation.hypotheses if h.key == "energy")
    cands = [lab.candidates[k] for k in energy.candidates]
    assert any(c.action["type"] == "sleep_cell" for c in cands)
    for c in cands:
        assert c.horizon[0] == SLOW_HORIZON
    assert lab.propose({"type": "set_mobility", "hysteresisDb": 2.0, "tttS": 1.5}, "x", "operator").horizon[0] == HORIZON


def test_missions_catalog_and_smoothing():
    from twin.missions import MISSIONS, SMOOTH_TICKS

    assert set(MISSIONS) == {"concert", "festival", "blackout", "rush"}
    tw = Twin(seed=7, use_sumo=False)
    tw.lab.enabled = False
    tw.missions.start("rush")
    for _ in range(SMOOTH_TICKS + 2):
        tw.tick()
    o = tw.missions.active["objectives"][0]
    assert len(o["buf"]) == SMOOTH_TICKS and o["now"] == round(sum(o["buf"]) / SMOOTH_TICKS, 4)
