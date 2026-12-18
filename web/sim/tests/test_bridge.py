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
    for i in range(80):
        call("POST", "/api/cells", {"type": "small", "x": 20 + (i % 9) * 100, "y": 20 + (i // 9) * 100})
    assert len(tw.cells) == 60
    status, data = call("POST", "/api/cells", {"type": "macro", "x": 955, "y": 955})
    assert status == 400 and "maximum" in data["detail"]
