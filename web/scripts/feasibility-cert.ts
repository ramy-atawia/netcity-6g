/**
 * Exact engine certificates for design feasibility (pairs with scripts/feasibility.py).
 * Usage: node --experimental-strip-types scripts/feasibility-cert.ts
 */
import { play } from "../src/game/bots.ts";
import { MAX_POP, evaluate, newGame, SITES } from "../src/game/engine.ts";
import { DEFAULT_PARAMS } from "../src/game/params.ts";

function marketSize(): number {
  const g = newGame();
  return g.tiles.reduce((a, t) => a + (t.zone === "water" ? 0 : MAX_POP[t.zone]), 0);
}

function startSnapshot() {
  const g = newGame();
  const e = evaluate(g);
  return {
    cash: g.cash,
    pop: Math.round(e.population),
    sites: g.sites.map((s) => s.type),
    netPerHour: e.net,
    market: marketSize(),
  };
}

type Row = { name: string; required: boolean; ok: boolean; detail: string };

function main() {
  const rows: Row[] = [];
  const snap = startSnapshot();
  rows.push({
    name: "start_state",
    required: false,
    ok: true,
    detail: `cash=${snap.cash} pop=${snap.pop} sites=${snap.sites.join("+")} net/h=${snap.netPerHour.toFixed(0)} market=${snap.market}`,
  });

  const idle = play("idle", 60);
  const idleOk =
    idle.status === "lost" && idle.day >= 15 && idle.day <= 40;
  rows.push({
    name: "idle_fails",
    required: true,
    ok: idleOk,
    detail: `${idle.status}@day${idle.day} (want lost in ~20–35d; accept 15–40)`,
  });

  const sensible = play("sensible", 45);
  const surviveOk = sensible.status === "playing" && sensible.cash > 0;
  rows.push({
    name: "sensible_survives_45d",
    required: true,
    ok: surviveOk,
    detail: `${sensible.status}@day${sensible.day} cash=${sensible.cash} share=${sensible.share} sites=${sensible.sites} ${sensible.verdict}`,
  });

  const careless = play("careless", 30);
  rows.push({
    name: "careless_fails_fast",
    required: false,
    ok: careless.status === "lost",
    detail: `${careless.status}@day${careless.day}`,
  });

  // Necessary numeric printout for the Python LP (market, start pop)
  console.log("NetCity feasibility certificates (exact engine)");
  console.log("=".repeat(60));
  console.log(
    `params: startCash=${DEFAULT_PARAMS.startCash} overhead/day=${DEFAULT_PARAMS.overheadPerDay} taxScale=${DEFAULT_PARAMS.taxScale}`,
  );
  console.log(
    `sites: macro cap=${SITES.macro.capacity} small=${SITES.small.capacity} subthz=${SITES.subthz.capacity}`,
  );

  let failed = false;
  for (const r of rows) {
    const flag = r.ok ? "OK " : "FAIL";
    const req = r.required ? "required" : "info";
    console.log(`[${flag}] (${req}) ${r.name}: ${r.detail}`);
    if (r.required && !r.ok) failed = true;
  }
  console.log("=".repeat(60));
  console.log(
    failed
      ? "RESULT: INFEASIBLE — required engine certificate failed"
      : "RESULT: FEASIBLE — required engine certificates passed",
  );
  console.log(`MARKET_SIZE=${snap.market}`);
  console.log(`START_POP=${snap.pop}`);
  process.exit(failed ? 1 : 0);
}

main();
