import json

import pytest

from twin import bridge
from twin.economy import AGENT_ENABLE_FEE, ECON_DAY_S, MIMO_COST, SELL_REFUND
from twin.engine import Twin
from twin.ran.cells import CELL_TYPES


@pytest.fixture()
def tw():
    t = Twin(seed=7, use_sumo=False)
    t.lab.enabled = False
    for _ in range(15):
        t.tick()
    return t


def test_cash_follows_revenue_minus_costs(tw):
    e = tw.economy
    before = e.cash
    for _ in range(10):
        tw.tick()
    expected = (e.revenue_day - e.opex_day) * 10 / ECON_DAY_S
    assert e.revenue_day > 0 and e.opex_day > 0
    assert e.cash - before == pytest.approx(expected, rel=0.5)


def test_build_costs_cash_takes_time_and_sells_for_half(tw):
    e = tw.economy
    before = e.cash
    cell = tw.add_cell("small", 600, 300, construct=True)
    price = CELL_TYPES["small"].capex
    assert e.cash == before - price and cell.build_left > 0 and not cell.active
    for _ in range(int(cell.build_left) + 1):
        tw.tick()
    assert cell.active and cell.build_left == 0
    cash = e.cash
    refund = e.sell(cell.cid)
    assert refund == SELL_REFUND * price and e.cash == cash + refund
    assert tw.cell_by_id(cell.cid) is None and cell.cid not in e.assets


def test_cannot_spend_more_than_cash(tw):
    tw.economy.cash = 1_000
    n = len(tw.cells)
    with pytest.raises(ValueError, match="not enough cash"):
        tw.add_cell("macro", 500, 500)
    assert len(tw.cells) == n and tw.economy.cash == 1_000


def test_upgrade_adds_gain_and_costs_money(tw):
    e = tw.economy
    c = tw.cells[0]
    cost, before = MIMO_COST[c.ctype.key], e.cash
    e.upgrade(c.cid)
    assert e.cash == before - cost and c.tx_boost_db == 3.0
    e.upgrade(c.cid)
    with pytest.raises(ValueError, match="maximum"):
        e.upgrade(c.cid)


def test_agent_licence_charged_only_when_enabling(tw):
    e = tw.economy
    agent = tw.agents[0]
    agent.enabled = False
    before = e.cash
    e.license_agent(agent)
    assert e.cash == before - AGENT_ENABLE_FEE
    agent.enabled = True
    e.license_agent(agent)
    assert e.cash == before - AGENT_ENABLE_FEE


def test_poor_service_loses_subscribers(tw):
    e = tw.economy
    for c in tw.cells:
        c.failed = True
    tw.topology_version += 1
    start = e.subs
    for _ in range(40):
        tw.tick()
    assert e.subs < start and e.q < 0.85


def test_projection_pays_back_only_when_service_improves(tw):
    e = tw.economy
    good = e.project(60_000, 0.05)
    bad = e.project(60_000, -0.02)
    assert good["netPerDay"] > 0 and good["paybackDays"] and good["paybackBestDays"] <= good["paybackWorstDays"]
    assert bad["paybackDays"] is None


def test_forks_have_no_economy_and_do_not_charge(tw):
    f = tw.fork(seed=1)
    assert f.economy is None
    before = tw.economy.cash
    f.add_cell("macro", 500, 500)
    assert tw.economy.cash == before


def test_economy_routes():
    t = Twin(seed=7, use_sumo=False)
    t.lab.enabled = False
    bridge.twin = t
    for _ in range(15):
        t.tick()

    def call(method, path, body=None):
        out = json.loads(bridge.handle(method, path, json.dumps(body) if body is not None else None))
        return out["status"], out["data"]

    s, d = call("POST", "/api/economy/preview", {"kind": "build", "type": "subthz", "x": 480, "y": 300})
    assert s == 200 and {"capex", "netPerDay", "paybackDays", "affordable"} <= d.keys()
    s, d = call("POST", "/api/cells", {"type": "small", "x": 600, "y": 300})
    assert s == 200 and d["buildLeft"] > 0
    s, d = call("POST", f"/api/cells/{d['id']}/upgrade")
    assert s == 409 or s == 200
    s, d = call("DELETE", "/api/cells/1")
    assert s == 200 and d["refund"] > 0
    t.economy.cash = 10
    s, d = call("POST", "/api/cells", {"type": "macro", "x": 100, "y": 100})
    assert s == 400 and "not enough cash" in d["detail"]
    s, d = call("GET", "/api/economy")
    assert s == 200 and d["cash"] == 10
    assert t.state()["economy"]["cash"] == 10
    bridge.twin = None


def test_lab_candidates_carry_a_projected_return():
    t = Twin(seed=4, use_sumo=False)
    for _ in range(45):
        t.tick()
    t.lab.drain(max_steps=1500)
    tested = [c for c in t.lab.to_json()["candidates"] if c["levels"]]
    assert tested and all(c["roi"] is not None and "paybackDays" in c["roi"] for c in tested)
