import pytest
from fastapi.testclient import TestClient

from twin.engine import Twin
from twin.traffic import PERSONAS, PROFILES, VEHICLE_TYPES


def agent(tw, key):
    return next(a for a in tw.agents if a.key == key)


@pytest.fixture(scope="module")
def twin():
    tw = Twin(seed=5, use_sumo=False)
    for _ in range(40):
        tw.tick()
    yield tw
    tw.close()


def test_profile_changes_crowd_and_mix(twin):
    peds_before = sum(1 for u in twin.ues.values() if u.kind == "pedestrian")
    twin.set_profile("festival")
    for _ in range(30):
        twin.tick()
    peds_after = sum(1 for u in twin.ues.values() if u.kind == "pedestrian")
    assert peds_after > peds_before * 1.15
    assert twin.profile["xrAdoption"] == PROFILES["festival"]["xrAdoption"]
    twin.set_profile(None, xrAdoption=0.5)
    assert twin.profile["xrAdoption"] == 0.5
    with pytest.raises(ValueError):
        twin.set_profile("carnival")
    twin.set_profile("weekday")


def test_snapshot_carries_subtypes_and_signals(twin):
    st = twin.state()
    u = st["ues"]
    assert len(u["v"]) == len(u["id"])
    for k, v in zip(u["k"], u["v"]):
        if k == 0:
            assert 0 <= v < len(VEHICLE_TYPES)
        elif k == 1:
            assert 0 <= v < len(PERSONAS)
    assert isinstance(st["signals"], str)


def test_zone_kpis_and_happiness(twin):
    st = twin.state()
    keys = {z["key"] for z in st["zones"]}
    assert {"downtown", "arena", "residential"} <= keys
    for z in st["zones"]:
        assert 0 <= z["satisfaction"] <= 1
        assert z["active"] <= z["devices"]
    assert 0 <= st["happiness"] <= 100


def test_outage_raises_alert_and_repair_recommendation(twin):
    agent(twin, "healing").enabled = False
    twin.trigger("outage")
    failed = next(c for c in twin.cells if c.failed)
    for _ in range(25):
        twin.tick()
    st = twin.state()
    assert any(a["kind"] == "outage" for a in st["alerts"])
    recs = {r["key"]: r for r in st["advisor"]["open"]}
    assert f"repair:{failed.cid}" in recs
    assert "agent:healing" in recs

    rid = recs[f"repair:{failed.cid}"]["id"]
    twin.lab.drain(max_steps=3000)
    assert twin.lab.evidence_for({"type": "repair", "cellId": failed.cid})["status"] == "cleared"
    with twin.lock:
        twin.advisor.apply(rid)
    assert not twin.cell_by_id(failed.cid).failed
    for _ in range(35):
        twin.tick()
    done = [r for r in twin.advisor.history if r.id == rid]
    assert done and done[0].outcome
    agent(twin, "healing").enabled = True


def test_recommendation_ids_are_stable_across_scans(twin):
    twin.trigger("stadium")
    for _ in range(60):
        twin.tick()
    first = {r.id for r in twin.advisor.recs.values() if r.status == "open"}
    for _ in range(25):
        twin.tick()
    second = {r.id for r in twin.advisor.recs.values() if r.status == "open"}
    if first:
        assert first & second, "open recommendations should survive rescans"


def test_api_profile_recommendations_and_ask(monkeypatch):
    monkeypatch.setenv("TWIN_NO_SUMO", "1")
    from twin.api import app

    with TestClient(app) as client:
        r = client.post("/api/profile", json={"key": "weekend"})
        assert r.status_code == 200 and r.json()["key"] == "weekend"
        assert client.post("/api/profile", json={"pedDensity": 9}).status_code == 422
        assert client.post("/api/recommendations/999999/apply").status_code == 404
        assert client.post("/api/recommendations/999999/dismiss").status_code == 404
        assert client.get("/api/llm").json()["available"] is False
        ans = client.post("/api/advisor/ask", json={"question": "Where is it slow?"}).json()
        assert ans["source"] == "built-in" and ans["answer"]
        world = client.get("/api/world").json()
        assert set(world["profiles"]) == set(PROFILES)
