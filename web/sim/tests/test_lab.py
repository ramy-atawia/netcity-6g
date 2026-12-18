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
