import assert from "node:assert/strict";
import { test } from "node:test";
import { SITES, activity, advance, build, demandScale, evaluate, idx, newGame, outlook, rivalQuality, sell, service } from "./engine.ts";
import { DEFAULT_PARAMS, params, setParams } from "./params.ts";
import { play } from "./bots.ts";

test("starts as a small village with two sites", () => {
  const g = newGame();
  assert.equal(g.sites.length, 2);
  assert.ok(evaluate(g).population < 1_500);
});

test("building costs money and sell refunds part of the price", () => {
  const g = newGame();
  const r = build(g, "small", 3, 1);
  assert.ok(r.ok);
  if (!r.ok) return;
  assert.equal(r.state.cash, g.cash - SITES.small.cost);
  const s = sell(r.state, r.state.nextId - 1);
  assert.ok(s.ok);
  if (s.ok) assert.equal(s.state.cash, g.cash - SITES.small.cost * (1 - params.sellRefund));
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
});

test("the outside world moves on: demand per person and rival quality rise", () => {
  assert.ok(demandScale(24 * 10) > demandScale(0));
  assert.ok(rivalQuality(24 * 10) > rivalQuality(0));
  assert.ok(rivalQuality(24 * 1000) <= params.rivalMax + 1e-9);
});

test("cash follows revenue minus costs as the clock runs", () => {
  const g = { ...newGame(), events: [] };
  const ev = evaluate(g);
  const n = advance(g, 0.25, { events: false });
  assert.ok(Math.abs(n.cash - (g.cash + ev.net * 0.25)) < 1e-6);
});

test("an outage removes coverage and a crowd raises traffic", () => {
  const g = newGame();
  const base = evaluate(g);
  const out = evaluate({ ...g, events: [{ kind: "outage", until: 99, x: 7, y: 4, siteId: 1, label: "Outage" }] });
  assert.ok(out.income < base.income);
  assert.equal(out.sites.get(1)?.down, true);
  const crowd = evaluate({ ...g, events: [{ kind: "crowd", until: 99, x: 7, y: 4, label: "Big crowd" }] });
  assert.ok(crowd.traffic > base.traffic);
});

test("wear builds up, costs money, and servicing resets it", () => {
  let g = newGame();
  g = advance(g, 24 * 10, { events: false });
  assert.ok(g.sites[0].wear > 0.2);
  const worn = evaluate(g).parts.maintenance;
  const r = service(g, g.sites[0].id);
  assert.ok(r.ok);
  if (!r.ok) return;
  assert.equal(r.state.sites[0].wear, 0);
  assert.ok(evaluate(r.state).parts.maintenance < worn);
});

test("poorly served people leave for the rival and well served people stay", () => {
  const good = advance(newGame(), 24 * 3, { events: false });
  const bare = newGame();
  const bad = advance({ ...bare, sites: [] }, 24 * 3, { events: false });
  assert.ok(evaluate(bad).population < evaluate(good).population);
});

test("the world is deterministic", () => {
  assert.deepEqual(advance(newGame(), 24 * 3), advance(newGame(), 24 * 3));
});

test("outlook is a projection and does not change the game", () => {
  const g = newGame();
  const before = JSON.stringify(g);
  const o = outlook(g);
  assert.equal(JSON.stringify(g), before);
  assert.ok(["thriving", "stable", "profitable-shrinking", "growing-burning", "declining", "insolvent"].includes(o.verdict));
});

test("design targets: idle loses, careless loses fast, a sensible operator survives", () => {
  setParams(DEFAULT_PARAMS);
  const idle = play("idle", 60);
  const careless = play("careless", 60);
  const sensible = play("sensible", 60);
  assert.equal(idle.status, "lost");
  assert.ok(idle.day >= 15 && idle.day <= 40, `idle lost on day ${idle.day}`);
  assert.equal(careless.status, "lost");
  assert.ok(careless.day <= 15, `careless lost on day ${careless.day}`);
  assert.equal(sensible.status, "playing", `sensible ended ${sensible.status} on day ${sensible.day}`);
});

test("empty tiles do not create phantom demand on sites", () => {
  const g = newGame();
  g.tiles = g.tiles.map((t) => ({ ...t, pop: 0 }));
  for (const [, s] of evaluate(g).sites) assert.equal(s.load, 0);
});

test("overlapping sites share a tile's demand instead of double-counting it", () => {
  const g = newGame();
  const one = evaluate({ ...g, sites: [{ id: 1, type: "macro", x: 7, y: 4, wear: 0 }] });
  const two = evaluate({
    ...g,
    sites: [
      { id: 1, type: "macro", x: 7, y: 4, wear: 0 },
      { id: 2, type: "macro", x: 7, y: 5, wear: 0 },
    ],
  });
  const a = one.sites.get(1)!.load;
  const b = two.sites.get(1)!.load + two.sites.get(2)!.load;
  assert.ok(Math.abs(a - b) < 1e-6, `one=${a} sum=${b}`);
  assert.ok(two.sites.get(1)!.load < a * 0.75);
});

test("overlapping capacity-limited sites serve only their allocated share of demand", () => {
  const g = newGame();
  const target = idx(7, 4);
  const tiles = g.tiles.map((t, i) => ({ ...t, pop: i === target ? 2_000 : 0 }));
  const crowded = {
    ...g,
    tiles,
    sites: [
      { id: 1, type: "small" as const, x: 7, y: 4, wear: 0 },
      { id: 2, type: "small" as const, x: 7, y: 4, wear: 0 },
    ],
  };
  const ev = evaluate(crowded);
  const demand = ev.tiles[target].demand;
  const expectedServed = Math.min(1, (2 * SITES.small.capacity) / demand);
  assert.ok(Math.abs(ev.tiles[target].served - expectedServed) < 1e-6,
    `served=${ev.tiles[target].served} expected=${expectedServed}`);
});
