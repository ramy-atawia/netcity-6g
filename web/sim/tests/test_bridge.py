import json

import pytest

from twin import bridge


def call(method, path, body=None):
    out = json.loads(bridge.handle(method, path, json.dumps(body) if body is not None else None))
    return out["status"], out["data"]


@pytest.fixture(scope="module", autouse=True)
def booted():
    bridge.boot(3)
    yield
    bridge.twin.close()
    bridge.twin = None


def test_state_has_ue_snapshot_right_after_boot():
    status, state = call("GET", "/api/state")
    assert status == 200
    assert len(state["ues"]["id"]) > 0


def test_routes_match_the_http_api():
    assert call("GET", "/api/health")[1]["runtime"] == "browser"
    assert call("POST", "/api/control", {"speed": 5})[1]["speed"] == 5
    assert call("POST", "/api/control", {"speed": 99})[0] == 422
    status, cell = call("POST", "/api/cells", {"type": "small", "x": 300, "y": 300})
    assert status == 200
    assert call("PATCH", f"/api/cells/{cell['id']}", {"sleeping": True})[1]["sleeping"] is True
    assert call("DELETE", f"/api/cells/{cell['id']}")[0] == 200
    assert call("DELETE", f"/api/cells/{cell['id']}")[0] == 404
    assert call("POST", "/api/scenario", {"name": "nope"})[0] == 422
    assert call("POST", "/api/advisor/ask", {"question": "why?"})[1]["source"] == "built-in"
    assert call("GET", "/api/unknown")[0] == 404


def test_site_cap():
    tw = bridge.twin
    tw.economy.cash = 10_000_000
    for i in range(80):
        call("POST", "/api/cells", {"type": "small", "x": 20 + (i % 9) * 100, "y": 20 + (i // 9) * 100})
    assert len(tw.cells) == 60
    status, data = call("POST", "/api/cells", {"type": "macro", "x": 955, "y": 955})
    assert status == 400 and "maximum" in data["detail"]


def test_lab_routes_and_trust_boundary():
    tw = bridge.twin
    tw.reset()
    tw.tick()
    tw.trigger("stadium")
    for _ in range(40):
        tw.tick()
    tw.lab.drain(max_steps=400)
    status, lab = call("GET", "/api/lab")
    assert status == 200 and lab["investigation"] is not None
    assert lab["stats"]["experiments"] > 0 and lab["worldModel"]["samples"] > 0
    cand = next(c for c in lab["candidates"] if c["status"] not in ("cleared", "applied"))
    status, data = call("POST", f"/api/lab/candidates/{cand['id']}/apply")
    assert status == 409
    assert call("POST", f"/api/lab/candidates/{cand['id']}/apply", {"override": True})[0] == 200
    assert tw.lab.applied[-1]["override"] is True
    assert call("GET", "/api/lab/dataset")[1]["count"] > 0
    assert "Candidate id=" in call("GET", "/api/advisor/context")[1]["lab"]


def test_missions():
    status, data = call("GET", "/api/missions")
    assert status == 200 and len(data["catalog"]) == 4
    status, m = call("POST", "/api/missions/start", {"key": "rush"})
    assert status == 200 and m["title"] == "Rush hour"
    tw = bridge.twin
    for _ in range(int(m["duration"]) + 2):
        tw.tick()
    r = tw.missions.to_json()["result"]
    assert r is not None and 0 <= r["score"] <= 100 and r["grade"] in "SABCD"
    assert tw.paused
    call("POST", "/api/missions/stop")
