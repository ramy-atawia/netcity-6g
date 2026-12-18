import assert from "node:assert/strict";
import { test } from "node:test";
import { advance, evaluate, newGame, outlook } from "./engine.ts";
import { checkOutlookPure, checkStepInvariants } from "./invariants.ts";
import { createFlightRecorder } from "./recorder.ts";

test("healthy advance step passes cash and bounds invariants", () => {
  const before = newGame();
  const ev = evaluate(before);
  const after = advance(before, 0.25, { events: false });
  const faults = checkStepInvariants({ before, after, ev, dt: 0.25 });
  assert.deepEqual(faults, []);
});

test("outlook does not mutate the live game (I-outlook-pure)", () => {
  const g = newGame();
  const snap = structuredClone(g);
  outlook(g);
  assert.deepEqual(checkOutlookPure(snap, g), []);
  assert.equal(g.cash, snap.cash);
  assert.equal(g.t, snap.t);
  assert.equal(g.seed, snap.seed);
});

test("recorder captures no faults on a short clean run", () => {
  const g = newGame();
  const rec = createFlightRecorder({ seed: g.seed });
  advance(g, 2, { events: false, recorder: rec });
  const log = rec.exportLog();
  assert.equal(log.invariantFailures.length, 0);
  assert.ok(!log.records.some((r) => r.kind === "fault"));
});

test("empty town has zero site load (I-empty-load premise)", () => {
  const g = newGame();
  g.tiles = g.tiles.map((t) => ({ ...t, pop: 0 }));
  const ev = evaluate(g);
  assert.equal(ev.population, 0);
  for (const se of ev.sites.values()) assert.equal(se.load, 0);
});

test("I-cash-integral detects a forged cash jump", () => {
  const before = newGame();
  const ev = evaluate(before);
  const after = { ...before, cash: before.cash + 999_999 };
  const faults = checkStepInvariants({ before, after, ev, dt: 0.25 });
  assert.ok(faults.some((f) => f.id === "I-cash-integral"));
});
