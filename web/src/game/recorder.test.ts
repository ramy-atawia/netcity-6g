import assert from "node:assert/strict";
import { test } from "node:test";
import { advance, build, newGame, outlook } from "./engine.ts";
import { createFlightRecorder, formatFlightSummary, summarizeFlightLog } from "./recorder.ts";

test("recorder ring buffer stores ticks from advance", () => {
  const g = newGame();
  const rec = createFlightRecorder({ seed: g.seed, capacity: 50 });
  advance(g, 1, { events: false, recorder: rec });
  assert.equal(rec.size(), 4); // 1 hour / 0.25 step
  const log = rec.exportLog();
  assert.equal(log.version, 1);
  assert.equal(log.seed, g.seed);
  assert.ok(log.records.every((r) => r.kind === "tick"));
  assert.ok(log.records[0] && log.records[0].kind === "tick" && typeof log.records[0].cash === "number");
});

test("outlook does not write to a recorder (advance without recorder)", () => {
  const g = newGame();
  const rec = createFlightRecorder({ seed: g.seed });
  const before = rec.size();
  outlook(g);
  assert.equal(rec.size(), before);
});

test("actions can be recorded separately", () => {
  const g = newGame();
  const rec = createFlightRecorder({ seed: g.seed });
  const r = build(g, "small", 3, 1);
  assert.ok(r.ok);
  if (!r.ok) return;
  rec.recordAction({
    t: g.t,
    action: "build",
    detail: { type: "small", x: 3, y: 1 },
    cashBefore: g.cash,
    cashAfter: r.state.cash,
  });
  const log = rec.exportLog();
  assert.equal(log.records.length, 1);
  assert.equal(log.records[0]?.kind, "action");
});

test("ring buffer drops oldest when full", () => {
  const rec = createFlightRecorder({ seed: 1, capacity: 3 });
  for (let i = 0; i < 5; i++) {
    rec.recordTick({
      t: i,
      cash: i,
      pop: 0,
      share: 0,
      sat: 0,
      hap: 0,
      rival: 0,
      demand: 1,
      income: 0,
      cost: 0,
      net: 0,
      parts: { overhead: 0, upkeep: 0, energy: 0, maintenance: 0 },
      sites: 0,
      events: 0,
      stage: 4,
    });
  }
  assert.equal(rec.size(), 3);
  assert.equal(rec.written(), 5);
  const first = rec.exportLog().records[0];
  assert.ok(first && first.kind === "tick" && first.t === 2);
});

test("summarizeFlightLog counts actions and cash span", () => {
  const g = newGame();
  const rec = createFlightRecorder({ seed: g.seed });
  advance(g, 0.5, { events: false, recorder: rec });
  const built = build(g, "small", 3, 1);
  assert.ok(built.ok);
  if (!built.ok) return;
  rec.recordAction({
    t: g.t,
    action: "build",
    detail: { type: "small", x: 3, y: 1 },
    cashBefore: g.cash,
    cashAfter: built.state.cash,
  });
  const log = rec.exportLog();
  const s = summarizeFlightLog(log);
  assert.equal(s.builds, 1);
  assert.equal(s.actions, 1);
  assert.ok(s.ticks >= 1);
  assert.ok(s.actionLines.some((l) => l.includes("build")));
  assert.ok(formatFlightSummary(log).includes("builds=1"));
});
