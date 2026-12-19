import assert from "node:assert/strict";
import { test } from "node:test";
import { buildCoachOptions, buildSemIfPayload } from "./candidates.ts";
import { newGame } from "./engine.ts";

test("coach options are engine-legal and include wait", () => {
  const g = newGame();
  const opts = buildCoachOptions(g);
  assert.ok(opts.some((o) => o.id === "wait"));
  assert.ok(opts.length >= 2);
  for (const o of opts) {
    if (o.action.kind === "service" || o.action.kind === "build") {
      assert.ok(g.cash >= o.action.cost, `unaffordable ${o.id}`);
    }
  }
  const payload = buildSemIfPayload(g, opts);
  assert.equal(payload.options.length, opts.length);
  assert.match(payload.question, /NetCity/);
  assert.ok(typeof (payload.state as { operator_briefing?: string }).operator_briefing === "string");
});
