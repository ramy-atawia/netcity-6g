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
export const STEP_HOURS = 0.25;
export const MILESTONES = [1_000, 2_000, 4_000, 8_000];
export const WEAR_FACTOR = 0.3;
export const EVENT_CHANCE_PER_HOUR = 0.035;

const gauss = (h: number, mu: number, sd: number) => {
  const d = Math.min(Math.abs(h - mu), 24 - Math.abs(h - mu));
  return Math.exp(-(d * d) / (2 * sd * sd));
};
const RAW_ACTIVITY: Record<Exclude<Zone, "water">, (h: number) => number> = {
  home: (h) => 0.35 + 0.9 * gauss(h, 8, 1.5) + 1.3 * gauss(h, 20, 2.2),
  shops: (h) => 0.2 + 1.4 * gauss(h, 13, 3),
  industry: (h) => 0.3 + 1.0 * gauss(h, 13, 4.5),
};
const ACTIVITY_MEAN = Object.fromEntries(
  (Object.keys(RAW_ACTIVITY) as Exclude<Zone, "water">[]).map((z) => {
    let sum = 0;
    for (let i = 0; i < 96; i++) sum += RAW_ACTIVITY[z](i / 4);
    return [z, sum / 96];
  }),
) as Record<Exclude<Zone, "water">, number>;

export function activity(zone: Zone, hour: number): number {
  if (zone === "water") return 0;
  return RAW_ACTIVITY[zone](hour % 24) / ACTIVITY_MEAN[zone];
}

const TAX_PER_PERSON: Record<Exclude<Zone, "water">, number> = { home: 6, shops: 13, industry: 8 };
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

export interface GameEvent {
  kind: "stadium" | "outage";
  until: number;
  x: number;
  y: number;
  siteId?: number;
  label: string;
}

export interface GameState {
  t: number;
  day: number;
  cash: number;
  tiles: Tile[];
  sites: Site[];
  nextId: number;
  seed: number;
  log: LogEntry[];
  history: { t: number; income: number; cost: number; traffic: number }[];
  events: GameEvent[];
  acc: number[];
  accN: number;
  milestone: number;
  recent: { income: number; cost: number }[];
  status: "playing" | "lost";
}

export interface TileEval {
  served: number;
  demand: number;
  income: number;
}

export interface SiteEval {
  load: number;
  covered: number;
  down: boolean;
}

export interface Evaluation {
  traffic: number;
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

export function clockStr(t: number) {
  const h = Math.floor(t % 24);
  const m = Math.floor((t % 1) * 60);
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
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
    t: 6,
    day: 1,
    cash: START_CASH,
    tiles,
    sites: [
      { id: 1, type: "macro", x: cx, y: cy },
      { id: 2, type: "small", x: cx, y: cy + 2 },
    ],
    nextId: 3,
    seed: 20261218,
    log: [{ day: 1, text: "Your village needs a network. The city runs live: build where blocks are unserved and watch the taxes." }],
    history: [],
    events: [],
    acc: tiles.map(() => 0),
    accN: 0,
    milestone: 0,
    recent: [],
    status: "playing",
  };
}

export function evaluate(g: GameState): Evaluation {
  const hour = g.t % 24;
  const siteEval = new Map<number, SiteEval>();
  const covering: Site[][] = g.tiles.map(() => []);
  const stadiums = g.events.filter((e) => e.kind === "stadium");
  const downIds = new Set(g.events.filter((e) => e.kind === "outage").map((e) => e.siteId));
  const mult = g.tiles.map((t, i) => {
    if (t.zone === "water" || t.pop === 0) return 0;
    const x = i % COLS;
    const y = Math.floor(i / COLS);
    const boost = stadiums.some((e) => Math.hypot(x - e.x, y - e.y) <= 1.6) ? 2.2 : 1;
    return activity(t.zone, hour) * boost;
  });
  const demandAt = g.tiles.map((t, i) => (t.zone === "water" ? 0 : t.pop * DEMAND_PER_PERSON[t.zone] * mult[i]));
  let upkeep = 0;
  for (const s of g.sites) {
    const spec = SITES[s.type];
    const down = downIds.has(s.id);
    let load = 0;
    let covered = 0;
    for (let y = 0; y < ROWS; y++) {
      for (let x = 0; x < COLS; x++) {
        if (Math.hypot(x - s.x, y - s.y) <= spec.radius) {
          if (!down) covering[idx(x, y)].push(s);
          load += demandAt[idx(x, y)];
          if (g.tiles[idx(x, y)].pop > 0) covered++;
        }
      }
    }
    const ratio = load / spec.capacity;
    siteEval.set(s.id, { load: down ? 0 : ratio, covered, down });
    upkeep += (spec.upkeep + (down ? 0 : spec.upkeep * WEAR_FACTOR * Math.max(0, ratio - 0.8))) / 24;
  }
  let income = 0;
  let population = 0;
  let servedPeople = 0;
  let traffic = 0;
  const tiles: TileEval[] = g.tiles.map((t, i) => {
    if (t.zone === "water" || t.pop === 0) return { served: 0, demand: 0, income: 0 };
    let unserved = 1;
    for (const s of covering[i]) unserved *= 1 - Math.min(1, 1 / Math.max(1, siteEval.get(s.id)!.load));
    const served = covering[i].length ? 1 - unserved : 0;
    const inc = ((t.pop * TAX_PER_PERSON[t.zone]) / 24) * mult[i] * served * served;
    income += inc;
    population += t.pop;
    servedPeople += t.pop * served;
    traffic += demandAt[i] * served;
    return { served, demand: demandAt[i], income: inc };
  });
  return {
    tiles,
    sites: siteEval,
    traffic: Math.round(traffic),
    income,
    upkeep,
    net: income - upkeep,
    population,
    happiness: population ? servedPeople / population : 0,
  };
}

function note(g: GameState, text: string): GameState {
  return { ...g, log: [{ day: g.day, text: `${clockStr(g.t)} ${text}` }, ...g.log].slice(0, 14) };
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
  const next = { ...g, cash: g.cash + refund, sites: g.sites.filter((q) => q.id !== id), events: g.events.filter((e) => e.siteId !== id) };
  return { ok: true, state: note(next, `Sold a ${SITES[s.type].label.toLowerCase()} for $${refund.toLocaleString("en-US")}.`) };
}

function neighbours(i: number) {
  const x = i % COLS;
  const y = Math.floor(i / COLS);
  return [[x + 1, y], [x - 1, y], [x, y + 1], [x, y - 1]].filter(([a, b]) => a >= 0 && b >= 0 && a < COLS && b < ROWS).map(([a, b]) => idx(a, b));
}

function grow(g: GameState): GameState {
  let seed = g.seed;
  const avg = g.acc.map((v) => (g.accN ? v / g.accN : 0));
  const tiles = g.tiles.map((t) => ({ ...t }));
  let settled = 0;
  tiles.forEach((t, i) => {
    if (t.zone === "water") return;
    if (t.pop > 0) {
      const served = avg[i];
      if (served >= 0.7) t.pop = Math.min(MAX_POP[t.zone], Math.round(t.pop * 1.1 + 4));
      else if (served < 0.4) t.pop = Math.max(0, Math.round(t.pop * 0.93 - 2));
    } else {
      const strong = neighbours(i).some((n) => g.tiles[n].pop > 0 && avg[n] >= 0.75);
      const [r, ns] = rng(seed);
      seed = ns;
      if (strong && r < 0.4) {
        t.pop = 40;
        settled++;
      }
    }
  });
  let next: GameState = { ...g, tiles, seed, acc: tiles.map(() => 0), accN: 0 };
  if (settled) next = note(next, `${settled} new block${settled > 1 ? "s" : ""} settled.`);
  const pop = tiles.reduce((a, t) => a + t.pop, 0);
  while (next.milestone < MILESTONES.length && pop >= MILESTONES[next.milestone]) {
    next = note({ ...next, milestone: next.milestone + 1 }, `Milestone: ${MILESTONES[next.milestone].toLocaleString("en-US")} people connected.`);
  }
  return next;
}

function maybeEvent(g: GameState): GameState {
  let seed = g.seed;
  const [r, s1] = rng(seed);
  seed = s1;
  if (r >= EVENT_CHANCE_PER_HOUR * STEP_HOURS || g.events.length >= 2) return { ...g, seed };
  const [kindR, s2] = rng(seed);
  const [pickR, s3] = rng(s2);
  seed = s3;
  let next: GameState = { ...g, seed };
  if (kindR < 0.6) {
    const pool = g.tiles.map((t, i) => ({ t, i })).filter(({ t }) => t.pop > 0 && t.zone !== "industry");
    if (!pool.length) return next;
    const { i } = pool[Math.floor(pickR * pool.length)];
    const x = i % COLS;
    const y = Math.floor(i / COLS);
    next = { ...next, events: [...next.events, { kind: "stadium", until: g.t + 3, x, y, label: "Big crowd" }] };
    return note(next, `A crowd gathers near (${x},${y}): traffic doubles there for 3 hours.`);
  }
  if (!g.sites.length) return next;
  const site = g.sites[Math.floor(pickR * g.sites.length)];
  if (g.events.some((e) => e.siteId === site.id)) return next;
  next = { ...next, events: [...next.events, { kind: "outage", until: g.t + 3, x: site.x, y: site.y, siteId: site.id, label: "Outage" }] };
  return note(next, `${SITES[site.type].label} at (${site.x},${site.y}) is down for 3 hours. Neighbouring sites can cover for it.`);
}

export function advance(g: GameState, hours: number): GameState {
  let cur = g;
  const steps = Math.round(hours / STEP_HOURS);
  for (let k = 0; k < steps && cur.status === "playing"; k++) {
    const ev = evaluate(cur);
    const hourBoundary = Math.abs(cur.t - Math.round(cur.t)) < 1e-9;
    const acc = cur.acc.map((v, i) => v + ev.tiles[i].served);
    const recent = hourBoundary ? [...cur.recent, { income: ev.income, cost: ev.upkeep }].slice(-24) : cur.recent;
    const history = hourBoundary ? [...cur.history, { t: cur.t, income: ev.income, cost: ev.upkeep, traffic: ev.traffic }].slice(-72) : cur.history;
    const prevDay = Math.floor(cur.t / 24);
    const t = cur.t + STEP_HOURS;
    let next: GameState = {
      ...cur,
      t,
      day: Math.floor(t / 24) + 1,
      cash: cur.cash + (ev.income - ev.upkeep) * STEP_HOURS,
      acc,
      accN: cur.accN + 1,
      recent,
      history,
      events: cur.events.filter((e) => e.until > t),
    };
    if (cur.events.length > next.events.length) next = note(next, "An event has ended.");
    if (Math.floor(t / 24) > prevDay) next = grow(next);
    next = maybeEvent(next);
    if (next.cash < 0) next = note({ ...next, cash: 0, status: "lost" }, "You ran out of cash.");
    cur = next;
  }
  return cur;
}
