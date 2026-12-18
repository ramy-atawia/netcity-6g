export const COLS = 14;
export const ROWS = 9;

export type SiteType = "macro" | "small" | "subthz";
export type Zone = "home" | "shops" | "industry" | "water";

export interface SiteSpec {
  label: string;
  cost: number;
  upkeep: number;
  radius: number;
  capacity: number;
  blurb: string;
}

export const SITES: Record<SiteType, SiteSpec> = {
  macro: { label: "Macro tower", cost: 60_000, upkeep: 2_800, radius: 3.2, capacity: 1_400, blurb: "Wide area, moderate capacity" },
  small: { label: "Small cell", cost: 15_000, upkeep: 800, radius: 1.6, capacity: 450, blurb: "Cheap, covers a few blocks" },
  subthz: { label: "Sub-THz hotspot", cost: 35_000, upkeep: 550, radius: 1.2, capacity: 1_000, blurb: "Tiny reach, huge capacity" },
};

export const SELL_REFUND = 0.5;
export const START_CASH = 150_000;
export const GOAL_POPULATION = 6_000;
export const GOAL_HAPPINESS = 0.75;
export const GOAL_DAYS = 40;

const TAX_PER_PERSON: Record<Exclude<Zone, "water">, number> = { home: 4, shops: 9, industry: 6 };
const DEMAND_PER_PERSON: Record<Exclude<Zone, "water">, number> = { home: 1, shops: 1.5, industry: 1 };
const MAX_POP: Record<Exclude<Zone, "water">, number> = { home: 520, shops: 380, industry: 260 };

export interface Tile {
  zone: Zone;
  pop: number;
}

export interface Site {
  id: number;
  type: SiteType;
  x: number;
  y: number;
}

export interface LogEntry {
  day: number;
  text: string;
}

export interface GameState {
  day: number;
  cash: number;
  tiles: Tile[];
  sites: Site[];
  nextId: number;
  seed: number;
  log: LogEntry[];
  history: { day: number; cash: number; pop: number }[];
  status: "playing" | "won" | "lost";
}

export interface TileEval {
  served: number;
  demand: number;
  income: number;
}

export interface SiteEval {
  load: number;
  covered: number;
}

export interface Evaluation {
  tiles: TileEval[];
  sites: Map<number, SiteEval>;
  income: number;
  upkeep: number;
  net: number;
  population: number;
  happiness: number;
}

export const idx = (x: number, y: number) => y * COLS + x;

function rng(seed: number): [number, number] {
  let t = (seed + 0x6d2b79f5) | 0;
  const next = t;
  t = Math.imul(t ^ (t >>> 15), t | 1);
  t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
  return [((t ^ (t >>> 14)) >>> 0) / 4294967296, next];
}

function layout(): Tile[] {
  const tiles: Tile[] = [];
  const cx = (COLS - 1) / 2;
  const cy = (ROWS - 1) / 2;
  let s = 7;
  for (let y = 0; y < ROWS; y++) {
    for (let x = 0; x < COLS; x++) {
      const d = Math.hypot((x - cx) / 1.4, y - cy);
      const [r, ns] = rng(s);
      s = ns;
      let zone: Zone = "home";
      if (d < 1.6) zone = "shops";
      else if (d > 3.9) zone = r < 0.55 ? "industry" : "home";
      else if (r < 0.18) zone = "shops";
      if ((x === 2 && y >= 5 && y <= 7) || (x === 11 && y <= 2) || (x === 3 && y === 7)) zone = "water";
      tiles.push({ zone, pop: 0 });
    }
  }
  return tiles;
}

export function newGame(): GameState {
  const tiles = layout();
  const cx = Math.round((COLS - 1) / 2);
  const cy = Math.round((ROWS - 1) / 2);
  for (const [dx, dy, pop] of [[0, 0, 220], [1, 0, 160], [-1, 0, 140], [0, 1, 150], [0, -1, 130], [2, 1, 90]] as const) {
    const t = tiles[idx(cx + dx, cy + dy)];
    if (t.zone !== "water") t.pop = pop;
  }
  return {
    day: 1,
    cash: START_CASH,
    tiles,
    sites: [
      { id: 1, type: "macro", x: cx, y: cy },
      { id: 2, type: "small", x: cx, y: cy + 2 },
    ],
    nextId: 3,
    seed: 20261218,
    log: [{ day: 1, text: "Your village needs a network. Build a site, then end the day to collect taxes." }],
    history: [],
    status: "playing",
  };
}

export function evaluate(g: GameState): Evaluation {
  const siteEval = new Map<number, SiteEval>();
  const covering: Site[][] = g.tiles.map(() => []);
  const demandAt = g.tiles.map((t) => (t.zone === "water" ? 0 : t.pop * DEMAND_PER_PERSON[t.zone]));
  for (const s of g.sites) {
    const r = SITES[s.type].radius;
    let load = 0;
    let covered = 0;
    for (let y = 0; y < ROWS; y++) {
      for (let x = 0; x < COLS; x++) {
        if (Math.hypot(x - s.x, y - s.y) <= r) {
          covering[idx(x, y)].push(s);
          load += demandAt[idx(x, y)];
          if (g.tiles[idx(x, y)].pop > 0) covered++;
        }
      }
    }
    siteEval.set(s.id, { load: load / SITES[s.type].capacity, covered });
  }
  let income = 0;
  let population = 0;
  let servedPeople = 0;
  const tiles: TileEval[] = g.tiles.map((t, i) => {
    if (t.zone === "water" || t.pop === 0) return { served: 0, demand: 0, income: 0 };
    let unserved = 1;
    for (const s of covering[i]) unserved *= 1 - Math.min(1, 1 / Math.max(1, siteEval.get(s.id)!.load));
    const served = covering[i].length ? 1 - unserved : 0;
    const inc = t.pop * TAX_PER_PERSON[t.zone] * served * served;
    income += inc;
    population += t.pop;
    servedPeople += t.pop * served;
    return { served, demand: demandAt[i], income: inc };
  });
  const upkeep = g.sites.reduce((a, s) => a + SITES[s.type].upkeep, 0);
  return {
    tiles,
    sites: siteEval,
    income: Math.round(income),
    upkeep,
    net: Math.round(income) - upkeep,
    population,
    happiness: population ? servedPeople / population : 0,
  };
}

function note(g: GameState, text: string): GameState {
  return { ...g, log: [{ day: g.day, text }, ...g.log].slice(0, 12) };
}

export type Result = { ok: true; state: GameState } | { ok: false; error: string };

export function build(g: GameState, type: SiteType, x: number, y: number): Result {
  if (g.status !== "playing") return { ok: false, error: "The game is over. Start a new one." };
  const tile = g.tiles[idx(x, y)];
  if (!tile || tile.zone === "water") return { ok: false, error: "You can't build on water." };
  if (g.sites.some((s) => s.x === x && s.y === y)) return { ok: false, error: "There is already a site here." };
  const spec = SITES[type];
  if (spec.cost > g.cash) return { ok: false, error: `You need $${spec.cost.toLocaleString("en-US")} for a ${spec.label.toLowerCase()}.` };
  const next = { ...g, cash: g.cash - spec.cost, sites: [...g.sites, { id: g.nextId, type, x, y }], nextId: g.nextId + 1 };
  return { ok: true, state: note(next, `Built a ${spec.label.toLowerCase()} for $${spec.cost.toLocaleString("en-US")}.`) };
}

export function sell(g: GameState, id: number): Result {
  if (g.status !== "playing") return { ok: false, error: "The game is over. Start a new one." };
  const s = g.sites.find((q) => q.id === id);
  if (!s) return { ok: false, error: "No site there." };
  const refund = SITES[s.type].cost * SELL_REFUND;
  const next = { ...g, cash: g.cash + refund, sites: g.sites.filter((q) => q.id !== id) };
  return { ok: true, state: note(next, `Sold a ${SITES[s.type].label.toLowerCase()} for $${refund.toLocaleString("en-US")}.`) };
}

export function endDay(g: GameState): GameState {
  if (g.status !== "playing") return g;
  const ev = evaluate(g);
  let seed = g.seed;
  const tiles = g.tiles.map((t) => ({ ...t }));
  const settled: string[] = [];
  const before = ev.tiles;
  const neighbours = (i: number) => {
    const x = i % COLS;
    const y = Math.floor(i / COLS);
    return [[x + 1, y], [x - 1, y], [x, y + 1], [x, y - 1]].filter(([a, b]) => a >= 0 && b >= 0 && a < COLS && b < ROWS).map(([a, b]) => idx(a, b));
  };
  tiles.forEach((t, i) => {
    if (t.zone === "water") return;
    const cap = MAX_POP[t.zone];
    if (t.pop > 0) {
      const served = before[i].served;
      if (served >= 0.7) t.pop = Math.min(cap, Math.round(t.pop * 1.1 + 4));
      else if (served < 0.4) t.pop = Math.max(0, Math.round(t.pop * 0.93 - 2));
    } else {
      const strong = neighbours(i).some((n) => g.tiles[n].pop > 0 && before[n].served >= 0.75);
      const [r, ns] = rng(seed);
      seed = ns;
      if (strong && r < 0.4) {
        t.pop = 40;
        settled.push(t.zone);
      }
    }
  });
  let next: GameState = { ...g, tiles, seed, day: g.day + 1, cash: g.cash + ev.net };
  const pop = tiles.reduce((a, t) => a + t.pop, 0);
  next.history = [...g.history, { day: g.day, cash: Math.round(next.cash), pop }].slice(-60);
  next = note(next, `Day ${g.day}: taxes $${ev.income.toLocaleString("en-US")}, upkeep $${ev.upkeep.toLocaleString("en-US")}.${settled.length ? ` ${settled.length} new block${settled.length > 1 ? "s" : ""} settled.` : ""}`);
  const after = evaluate(next);
  if (after.population >= GOAL_POPULATION && after.happiness >= GOAL_HAPPINESS) {
    return note({ ...next, status: "won" }, "Goal reached: your city is connected!");
  }
  if (next.cash < 0) return note({ ...next, status: "lost" }, "You ran out of cash.");
  if (next.day > GOAL_DAYS) return note({ ...next, status: "lost" }, `Day ${GOAL_DAYS} passed without reaching the goal.`);
  return next;
}
