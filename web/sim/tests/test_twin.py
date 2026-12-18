import numpy as np
import pytest
from fastapi.testclient import TestClient

from twin.engine import Twin
from twin.ran.channel import los_mask, pathloss_db, spectral_efficiency
from twin.ran.network import max_min_fair


def test_building_blocks_line_of_sight():
    boxes = np.array([[40, -10, 60, 10, 30]], dtype=np.float32)
    ues = np.array([[0.0, 0.0], [0.0, 50.0]])
    cells = np.array([[100.0, 0.0]])
    los = los_mask(ues, 1.5, cells, np.array([10.0]), boxes)
    assert not los[0, 0]
    assert los[1, 0]
    tall_mast = los_mask(ues[:1], 1.5, cells, np.array([200.0]), boxes)
    assert tall_mast[0, 0]


def test_pathloss_follows_38901():
    d = np.array([100.0])
    los = pathloss_db(d, np.array([3.5]), np.array([25.0]), 1.5, np.array([True]), np.array([0]))
    nlos = pathloss_db(d, np.array([3.5]), np.array([25.0]), 1.5, np.array([False]), np.array([0]))
    expected = 28 + 22 * np.log10(np.hypot(100, 23.5)) + 20 * np.log10(3.5)
    assert los[0] == pytest.approx(expected, abs=1e-6)
    assert nlos[0] > los[0]


def test_spectral_efficiency_bounds():
    se = spectral_efficiency(np.array([-15.0, 0.0, 60.0]), 7.4)
    assert se[0] == 0
    assert 0.5 < se[1] < 1
    assert se[2] == pytest.approx(7.4)


def test_max_min_fair_respects_budget():
    thr, used = max_min_fair(np.array([10.0, 100.0, 100.0]), np.array([0.01, 0.01, 0.01]))
    assert thr[0] == pytest.approx(10)
    assert thr[1] == pytest.approx(45)
    assert used == pytest.approx(1.0)


@pytest.fixture(scope="module")
def twin():
    tw = Twin(seed=3, use_sumo=False)
    for _ in range(60):
        tw.tick()
    yield tw
    tw.close()


def test_twin_serves_traffic(twin):
    k = twin.kpis
    assert k["ues"] > 200
    assert k["throughputGbps"] > 0.5
    assert 0 < k["satisfaction"] <= 1
    assert k["powerKw"] > 0


def test_outage_is_detected_and_healed(twin):
    twin.trigger("outage")
    failed = [c for c in twin.cells if c.failed]
    assert len(failed) == 1
    for _ in range(15):
        twin.tick()
    assert any(d.agent == "Self-Healing" and failed[0].name == d.target for d in twin.decisions)
    for _ in range(100):
        twin.tick()
    assert not twin.cell_by_id(failed[0].cid).failed


def test_new_cell_is_not_slept_during_commissioning(twin):
    cell = twin.add_cell("subthz", 20, 20)
    for _ in range(40):
        twin.tick()
    assert not cell.sleeping
    twin.remove_cell(cell.cid)


def test_heatmap_shape(twin):
    h = twin.heatmap()
    assert len(h["sinr"]) == h["n"] ** 2


def test_api_round_trip(monkeypatch):
    monkeypatch.setenv("TWIN_NO_SUMO", "1")
    from twin.api import app

    with TestClient(app) as client:
        assert client.post("/api/step").status_code == 200
        world = client.get("/api/world").json()
        assert world["world"]["buildings"]
        cell = client.post("/api/cells", json={"type": "subthz", "x": 100, "y": 100}).json()
        st = client.get("/api/state").json()
        assert any(c["id"] == cell["id"] for c in st["cells"])
        assert client.delete(f"/api/cells/{cell['id']}").status_code == 200
        r = client.post("/api/control", json={"paused": True}, headers={"sec-fetch-site": "cross-site"})
        assert r.status_code == 403
        assert client.post("/api/control", json={"intent": "green"}).json()["intent"] == "green"
        assert client.patch("/api/agents/energy", json={"enabled": False}).json()["enabled"] is False
