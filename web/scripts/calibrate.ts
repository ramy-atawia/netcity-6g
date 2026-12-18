// Random search over the world-model parameters against the design targets:
//   idle operator fails in ~8-14 real minutes, a sensible operator survives and thrives, a careless one fails fast.
// Usage: node --experimental-strip-types scripts/calibrate.ts [samples] [seed]
import { DEFAULT_PARAMS, params, setParams, type Params } from "../src/game/params.ts";
import { play } from "../src/game/bots.ts";

const SPACE: Partial<Record<keyof Params, [number, number]>> = {
  demandGrowthPerDay: [0.01, 0.05],
  rivalTauDays: [10, 30],
  rivalMax: [0.8, 0.95],
  overheadPerDay: [1_000, 4_000],
  taxScale: [1, 3],
  maintenanceFactor: [0.5, 2],
  joinRatePerDay: [0.15, 0.5],
  choiceWidth: [0.08, 0.2],
  wearDaysIdle: [20, 60],
  startCash: [100_000, 200_000],
};

let s = Number(process.argv[3] ?? 1);
const rnd = () => {
  s = (Math.imul(s, 1664525) + 1013904223) >>> 0;
  return s / 4294967296;
};

// One game day is about 24 real seconds, so 8-14 minutes is 20-35 days.
function score(): { penalty: number; detail: string } {
  const idle = play("idle", 60);
  const sensible = play("sensible", 60);
  const careless = play("careless", 60);
  let penalty = 0;
  const idleOk = idle.status === "lost" && idle.day >= 20 && idle.day <= 35;
  if (idle.status !== "lost") penalty += 40;
  else penalty += idleOk ? 0 : Math.abs(idle.day - 27) * 2;
  if (sensible.status === "lost") penalty += 40 + (60 - sensible.day);
  else {
    if (sensible.verdict !== "thriving") penalty += 10;
    penalty += Math.max(0, 0.3 - sensible.share) * 100;
  }
  if (careless.status !== "lost") penalty += 30;
  else penalty += Math.max(0, careless.day - 12);
  return { penalty, detail: `idle ${idle.status}@${idle.day} sensible ${sensible.status}@${sensible.day} share ${sensible.share} ${sensible.verdict} careless ${careless.status}@${careless.day}` };
}

const n = Number(process.argv[2] ?? 150);
let best = { penalty: Infinity, p: {} as Partial<Params>, detail: "" };
for (let i = 0; i < n; i++) {
  const p: Partial<Params> = {};
  for (const [k, [lo, hi]] of Object.entries(SPACE) as [keyof Params, [number, number]][]) p[k] = lo + (hi - lo) * rnd();
  setParams({ ...DEFAULT_PARAMS, ...p });
  const r = score();
  if (r.penalty < best.penalty) {
    best = { penalty: r.penalty, p, detail: r.detail };
    console.log(i, r.penalty.toFixed(1), r.detail);
  }
}
const rounded = Object.fromEntries(Object.entries(best.p).map(([k, v]) => [k, Math.abs(v as number) >= 100 ? Math.round(v as number / 100) * 100 : Math.round((v as number) * 1000) / 1000]));
console.log("BEST", best.penalty.toFixed(1), JSON.stringify(rounded));
setParams(DEFAULT_PARAMS);
void params;
