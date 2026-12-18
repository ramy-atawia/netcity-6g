import json

import pytest

from twin import bridge
from twin.economy import ECON_DAY_S, GROWTH_FLOOR, SELL_REFUND
from twin.engine import Twin
from twin.ran.cells import CELL_TYPES


@pytest.fixture()
def tw():
    t = Twin(seed=7, use_sumo=False)
    t.lab.enabled = False
    for _ in range(15):
        t.tick()
    return t


def test_cash_follows_income_minus_upkeep(tw):
    e = tw.economy
    before = e.cash
    for _ in range(10):
        tw.tick()
    assert e.income_day > 0 and e.upkeep_day > 0
    assert e.cash - before == pytest.approx((e.income_day - e.upkeep_day) * 10 / ECON_DAY_S, rel=0.5)


def test_districts_pay_in_proportion_to_service(tw):
    e = tw.economy
    full = e.income_day
    for c in tw.cells:
        c.failed = True
    tw.topology_version += 1
    for _ in range(5):
        tw.tick()
    assert e.income_day < 0.2 * full


def test_build_costs_cash_takes_time_and_sells_for_half(tw):
    e = tw.economy
    before = e.cash
    cell = tw.add_cell("small", 600, 300, construct=True)
    price = CELL_TYPES["small"].capex
    assert e.cash == before - price and cell.build_left > 0 and not cell.active
    assert e.site_upkeep_day(cell) == 0
    for _ in range(int(cell.build_left) + 1):
        tw.tick()
    assert cell.active and e.site_upkeep_day(cell) > 0
    cash = e.cash
    assert e.sell(cell.cid) == SELL_REFUND * price and e.cash == cash + SELL_REFUND * price
    assert tw.cell_by_id(cell.cid) is None


def test_sleeping_sites_cost_less(tw):
    c = tw.cells[0]
    awake = tw.economy.site_upkeep_day(c)
    c.sleeping = True
    assert tw.economy.site_upkeep_day(c) < awake


def test_cannot_spend_more_than_cash(tw):
    tw.economy.cash = 1_000
    n = len(tw.cells)
    with pytest.raises(ValueError, match="not enough cash"):
        tw.add_cell("macro", 500, 500)
    assert len(tw.cells) == n and tw.economy.cash == 1_000


def test_city_grows_when_served_and_shrinks_when_neglected():
    good = Twin(seed=7, use_sumo=False)
    good.lab.enabled = False
    bad = Twin(seed=7, use_sumo=False)
    bad.lab.enabled = False
    good.growth = bad.growth = 1.0
    for c in list(bad.cells):
        bad.cells.remove(c)
    for _ in range(40):
        good.tick()
        bad.tick()
    assert good.growth > 1.0
    assert bad.growth < 1.0 and bad.growth >= GROWTH_FLOOR


def test_forks_share_growth_and_have_no_economy(tw):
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

    s, d = call("POST", "/api/cells", {"type": "small", "x": 600, "y": 300})
    assert s == 200 and d["buildLeft"] > 0
    s, d = call("DELETE", "/api/cells/1")
    assert s == 200 and d["refund"] > 0
    t.economy.cash = 10
    s, d = call("POST", "/api/cells", {"type": "macro", "x": 100, "y": 100})
    assert s == 400 and "not enough cash" in d["detail"]
    s, d = call("GET", "/api/economy")
    assert s == 200 and d["cash"] == 10 and d["districts"]
    assert t.state()["economy"]["cash"] == 10
    bridge.twin = None
