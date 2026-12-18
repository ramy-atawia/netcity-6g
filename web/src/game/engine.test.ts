import assert from "node:assert/strict";
import { test } from "node:test";
import { SITES, build, endDay, evaluate, idx, newGame, sell, GOAL_DAYS } from "./engine.ts";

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

test("nothing happens until the day ends, and then cash follows net income", () => {
  const g = newGame();
  const ev = evaluate(g);
  const n = endDay(g);
  assert.equal(n.day, 2);
  assert.equal(n.cash, g.cash + ev.net);
});

test("a covered district pays more than an uncovered one", () => {
  const g = newGame();
  const bare = { ...g, sites: [] };
  assert.equal(evaluate(bare).income, 0);
  assert.ok(evaluate(g).income > 0);
});

test("doing nothing eventually fails the goal", () => {
  let g = newGame();
  while (g.status === "playing") g = endDay(g);
  assert.equal(g.status, "lost");
  assert.ok(g.day > GOAL_DAYS || g.cash < 0);
});

test("the game is deterministic", () => {
  let a = newGame();
  let b = newGame();
  for (let i = 0; i < 10; i++) {
    a = endDay(a);
    b = endDay(b);
  }
  assert.deepEqual(a, b);
});
