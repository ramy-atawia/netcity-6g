import assert from "node:assert/strict";
import { test } from "node:test";
import { SITES, activity, advance, build, evaluate, idx, newGame, sell } from "./engine.ts";

test("starts as a small village with two sites", () => {
  const g = newGame();
  assert.equal(g.sites.length, 2);
  assert.ok(evaluate(g).population < 1_500);
});

test("building costs money and sell refunds half", () => {
  const g = newGame();
  const r = build(g, "small", 3, 1);
  assert.ok(r.ok);
  if (!r.ok) return;
  assert.equal(r.state.cash, g.cash - SITES.small.cost);
  const s = sell(r.state, r.state.nextId - 1);
  assert.ok(s.ok);
  if (s.ok) assert.equal(s.state.cash, g.cash - SITES.small.cost / 2);
});

test("cannot build on water, on an occupied tile, or without cash", () => {
  const g = newGame();
  assert.ok(g.tiles[idx(2, 6)].zone === "water");
  assert.equal(build(g, "small", 2, 6).ok, false);
  assert.equal(build(g, "small", g.sites[0].x, g.sites[0].y).ok, false);
  assert.equal(build({ ...g, cash: 100 }, "small", 3, 1).ok, false);
});

test("daily activity averages 1 and peaks at different hours per zone", () => {
  for (const z of ["home", "shops", "industry"] as const) {
    let sum = 0;
    for (let i = 0; i < 96; i++) sum += activity(z, i / 4);
    assert.ok(Math.abs(sum / 96 - 1) < 0.01, z);
  }
  assert.ok(activity("home", 20) > activity("home", 3) * 2);
  assert.ok(activity("shops", 13) > activity("shops", 22) * 2);
});

test("cash follows revenue minus costs as the clock runs", () => {
  const g = { ...newGame(), events: [] };
  const ev = evaluate(g);
  const n = advance(g, 0.25);
  assert.equal(n.t, g.t + 0.25);
  assert.ok(Math.abs(n.cash - (g.cash + ev.net * 0.25)) < 1e-6);
});

test("an uncovered town earns nothing and costs nothing", () => {
  const g = { ...newGame(), sites: [] };
  const ev = evaluate(g);
  assert.equal(ev.income, 0);
  assert.equal(ev.upkeep, 0);
});

test("an outage removes coverage and a crowd raises traffic", () => {
  const g = newGame();
  const base = evaluate(g);
  const out = evaluate({ ...g, events: [{ kind: "outage", until: 99, x: 7, y: 4, siteId: 1, label: "Outage" }] });
  assert.ok(out.income < base.income);
  assert.equal(out.sites.get(1)?.down, true);
  const crowd = evaluate({ ...g, events: [{ kind: "stadium", until: 99, x: 7, y: 4, label: "Big crowd" }] });
  assert.ok(crowd.traffic > base.traffic);
});

test("growth happens at midnight and the world is deterministic", () => {
  let a = newGame();
  let b = newGame();
  const pop0 = evaluate(a).population;
  a = advance(a, 24 * 3);
  b = advance(b, 24 * 3);
  assert.deepEqual(a, b);
  assert.equal(a.day, 4);
  assert.notEqual(evaluate(a).population, pop0);
});

test("going broke ends the game and building is then refused", () => {
  const base = newGame();
  let g = { ...base, cash: 50, tiles: base.tiles.map((t) => ({ ...t, pop: 0 })) };
  g = advance(g, 24 * 6);
  assert.equal(g.status, "lost");
  assert.equal(build(g, "small", 3, 1).ok, false);
});
