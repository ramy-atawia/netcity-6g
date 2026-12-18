import { params } from "./params.ts";
import { checkStepInvariants } from "./invariants.ts";
import type { FlightRecorder } from "./recorder.ts";

export const COLS = 14;
export const ROWS = 9;
export const STEP_HOURS = 0.25;
export const EVENT_HOURS = 3;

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
export const MAX_POP: Record<Exclude<Zone, "water">, number> = { home: 520, shops: 380, industry: 260 };

export interface Tile {
  zone: Zone;
  pop: number;
  sat: number;
}

export interface Site {
  id: number;
  type: SiteType;
  x: number;
  y: number;
  wear: number;
}

export interface LogEntry {
  day: number;
  text: string;
}

export interface GameEvent {
  kind: "crowd" | "outage";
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
  rep: number;
  tiles: Tile[];
  sites: Site[];
  nextId: number;
  seed: number;
  log: LogEntry[];
  history: { t: number; income: number; cost: number; traffic: number; share: number; mine: number; rival: number }[];
  events: GameEvent[];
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
  tiles: TileEval[];
  sites: Map<number, SiteEval>;
  traffic: number;
  income: number;
  upkeep: number;
  parts: { overhead: number; upkeep: number; energy: number; maintenance: number };
  net: number;
  population: number;
  happiness: number;
  satisfaction: number;
  share: number;
}

export const idx = (x: number, y: number) => y * COLS + x;
const isLand = (z: Zone): z is Exclude<Zone, "water"> => z !== "water";
const MARKET = (tiles: Tile[]) => tiles.reduce((a, t) => a + (isLand(t.zone) ? MAX_POP[t.zone] : 0), 0);

export const rivalQuality = (t: number) => params.rivalStart + (params.rivalMax - params.rivalStart) * (1 - Math.exp(-t / 24 / params.rivalTauDays));
export const demandScale = (t: number) => 1 + params.demandGrowthPerDay * (t / 24);
const choice = (sat: number, rival: number) => 1 / (1 + Math.exp(-(sat - rival) / params.choiceWidth));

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
      tiles.push({ zone, pop: 0, sat: 0.6 });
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
    cash: params.startCash,
    rep: 0.6,
    tiles,
    sites: [
      { id: 1, type: "macro", x: cx, y: cy, wear: 0 },
      { id: 2, type: "small", x: cx, y: cy + 2, wear: 0 },
    ],
    nextId: 3,
    seed: 20261218,
    log: [{ day: 1, text: "06:00 A rival operator is also courting your town. Serve people better than the rival or they will switch." }],
    history: [],
    events: [],
    recent: [],
    status: "playing",
  };
}

export function evaluate(g: GameState): Evaluation {
  const hour = g.t % 24;
  const dscale = demandScale(g.t);
  const siteEval = new Map<number, SiteEval>();
  const covering: Site[][] = g.tiles.map(() => []);
  const crowds = g.events.filter((e) => e.kind === "crowd");
  const downIds = new Set(g.events.filter((e) => e.kind === "outage").map((e) => e.siteId));
  const mult = g.tiles.map((t, i) => {
    if (!isLand(t.zone)) return 0;
    const x = i % COLS;
    const y = Math.floor(i / COLS);
    const boost = crowds.some((e) => Math.hypot(x - e.x, y - e.y) <= 1.6) ? 2.2 : 1;
    return activity(t.zone, hour) * boost * dscale;
  });
  const demandAt = g.tiles.map((t, i) => (isLand(t.zone) ? t.pop * DEMAND_PER_PERSON[t.zone] * mult[i] : 0));
  // First pass: which live sites cover each tile.
  for (const s of g.sites) {
    if (downIds.has(s.id)) continue;
    const r = SITES[s.type].radius;
    for (let y = 0; y < ROWS; y++) {
      for (let x = 0; x < COLS; x++) {
        if (Math.hypot(x - s.x, y - s.y) <= r) covering[idx(x, y)].push(s);
      }
    }
  }
  // Split each tile's demand evenly among the sites that cover it, so overlapping sites share the load.
  const assigned = new Map<number, number>();
  for (const s of g.sites) assigned.set(s.id, 0);
  for (let i = 0; i < g.tiles.length; i++) {
    const n = covering[i].length;
    if (!n || demandAt[i] <= 0) continue;
    const share = demandAt[i] / n;
    for (const s of covering[i]) assigned.set(s.id, (assigned.get(s.id) ?? 0) + share);
  }
  const parts = { overhead: params.overheadPerDay / 24, upkeep: 0, energy: 0, maintenance: 0 };
  const serveFrac = new Map<number, number>();
  for (const s of g.sites) {
    const spec = SITES[s.type];
    const down = downIds.has(s.id);
    const load = assigned.get(s.id) ?? 0;
    const ratio = load / spec.capacity;
    let covered = 0;
    for (let y = 0; y < ROWS; y++) {
      for (let x = 0; x < COLS; x++) {
        if (Math.hypot(x - s.x, y - s.y) <= spec.radius && g.tiles[idx(x, y)].pop >= 1) covered++;
      }
    }
    siteEval.set(s.id, { load: down ? 0 : ratio, covered, down });
    // A site with no assigned demand is idle and fully available; otherwise it serves capacity/load of its share.
    serveFrac.set(s.id, down ? 0 : ratio <= 0 ? 1 : Math.min(1, 1 / ratio));
    parts.upkeep += spec.upkeep / 24;
    parts.energy += (spec.upkeep * params.energyFactor * (down ? 0 : Math.min(1.5, ratio))) / 24;
    parts.maintenance += (spec.upkeep * params.maintenanceFactor * s.wear) / 24;
  }
  let income = 0;
  let population = 0;
  let servedPeople = 0;
  let satPeople = 0;
  let traffic = 0;
  const tiles: TileEval[] = g.tiles.map((t, i) => {
    if (!isLand(t.zone)) return { served: 0, demand: 0, income: 0 };
    let unserved = 1;
    for (const s of covering[i]) unserved *= 1 - (serveFrac.get(s.id) ?? 0);
    const served = covering[i].length ? 1 - unserved : 0;
    const inc = ((t.pop * TAX_PER_PERSON[t.zone] * params.taxScale) / 24) * mult[i] * served * served;
    income += inc;
    population += t.pop;
    servedPeople += t.pop * served;
    satPeople += t.pop * t.sat;
    traffic += (t.pop * DEMAND_PER_PERSON[t.zone] * mult[i]) * served;
    return { served, demand: demandAt[i], income: inc };
  });
  const cost = parts.overhead + parts.upkeep + parts.energy + parts.maintenance;
  return {
    tiles,
    sites: siteEval,
    traffic: Math.round(traffic),
    income,
    upkeep: cost,
    parts,
    net: income - cost,
    population,
    happiness: population ? servedPeople / population : 0,
    satisfaction: population ? satPeople / population : 0,
    share: population / MARKET(g.tiles),
  };
}

function note(g: GameState, text: string): GameState {
  return { ...g, log: [{ day: g.day, text: `${clockStr(g.t)} ${text}` }, ...g.log].slice(0, 14) };
}

export type Result = { ok: true; state: GameState } | { ok: false; error: string };

const money = (n: number) => `$${Math.round(n).toLocaleString("en-US")}`;

export function build(g: GameState, type: SiteType, x: number, y: number): Result {
  if (g.status !== "playing") return { ok: false, error: "The game is over. Start a new one." };
  const tile = g.tiles[idx(x, y)];
  if (!tile || !isLand(tile.zone)) return { ok: false, error: "You can't build on water." };
  if (g.sites.some((s) => s.x === x && s.y === y)) return { ok: false, error: "There is already a site here." };
  const spec = SITES[type];
  if (spec.cost > g.cash) return { ok: false, error: `You need ${money(spec.cost)} for a ${spec.label.toLowerCase()}.` };
  const next = { ...g, cash: g.cash - spec.cost, sites: [...g.sites, { id: g.nextId, type, x, y, wear: 0 }], nextId: g.nextId + 1 };
  return { ok: true, state: note(next, `Built a ${spec.label.toLowerCase()} for ${money(spec.cost)}.`) };
}

export function sell(g: GameState, id: number): Result {
  if (g.status !== "playing") return { ok: false, error: "The game is over. Start a new one." };
  const s = g.sites.find((q) => q.id === id);
  if (!s) return { ok: false, error: "No site there." };
  const refund = SITES[s.type].cost * params.sellRefund * (1 - 0.5 * s.wear);
  const next = { ...g, cash: g.cash + refund, sites: g.sites.filter((q) => q.id !== id), events: g.events.filter((e) => e.siteId !== id) };
  return { ok: true, state: note(next, `Sold a ${SITES[s.type].label.toLowerCase()} for ${money(refund)}.`) };
}

export const serviceCost = (type: SiteType) => SITES[type].cost * params.serviceCostFraction;

export function service(g: GameState, id: number): Result {
  if (g.status !== "playing") return { ok: false, error: "The game is over. Start a new one." };
  const s = g.sites.find((q) => q.id === id);
  if (!s) return { ok: false, error: "Click one of your sites to service it." };
  const cost = serviceCost(s.type);
  if (cost > g.cash) return { ok: false, error: `Servicing costs ${money(cost)}.` };
  if (s.wear < 0.02) return { ok: false, error: "This site is already in good shape." };
  const next = { ...g, cash: g.cash - cost, sites: g.sites.map((q) => (q.id === id ? { ...q, wear: 0 } : q)) };
  return { ok: true, state: note(next, `Serviced a ${SITES[s.type].label.toLowerCase()} for ${money(cost)}.`) };
}

function neighbourPop(g: GameState, i: number) {
  const x = i % COLS;
  const y = Math.floor(i / COLS);
  let sum = 0;
  for (const [a, b] of [[x + 1, y], [x - 1, y], [x, y + 1], [x, y - 1]]) {
    if (a >= 0 && b >= 0 && a < COLS && b < ROWS) sum += g.tiles[idx(a, b)].pop;
  }
  return sum;
}

export interface AdvanceOptions {
  step?: number;
  events?: boolean;
  /** When set, each step appends a tick (and new crowd/outage events). Outlook must omit this. */
  recorder?: FlightRecorder;
  /** Learn-mode stage tag written on tick records (default 4 = full). */
  stage?: number;
}

export function advance(g: GameState, hours: number, opts: AdvanceOptions = {}): GameState {
  const dt = opts.step ?? STEP_HOURS;
  const useEvents = opts.events ?? true;
  const recorder = opts.recorder;
  const stage = opts.stage ?? 4;
  let cur = g;
  const steps = Math.round(hours / dt);
  for (let k = 0; k < steps && cur.status === "playing"; k++) {
    const ev = evaluate(cur);
    const rival = rivalQuality(cur.t);
    const hourBoundary = Math.abs(cur.t % 1) < 1e-6 || Math.abs(cur.t % 1 - 1) < 1e-6;
    let seed = cur.seed;
    const next: GameState = { ...cur, cash: cur.cash + (ev.income - ev.upkeep) * dt, t: cur.t + dt };
    next.day = Math.floor(next.t / 24) + 1;

    const aware = cur.tiles.map((t, i) => Math.min(1, (t.pop + 0.5 * neighbourPop(cur, i)) / params.awarenessPeople));
    next.tiles = cur.tiles.map((t, i) => {
      if (!isLand(t.zone)) return t;
      const qoe = ev.tiles[i].served;
      const tau = qoe < t.sat ? params.satTauDownHours : params.satTauUpHours;
      const sat = t.sat + ((qoe - t.sat) * dt) / tau;
      const target = MAX_POP[t.zone] * choice(sat, rival);
      const gap = target - t.pop;
      let pop = t.pop;
      if (gap > 0) pop += (gap * params.joinRatePerDay * aware[i] * (0.5 + cur.rep) * dt) / 24;
      else pop += (gap * params.leaveRatePerDay * dt) / 24;
      if (pop < 0.5 && gap < 0) pop = 0;
      return { ...t, sat, pop };
    });
    next.rep = cur.rep + ((ev.happiness - cur.rep) * dt) / (params.reputationTauDays * 24);

    const outageIds = new Set(cur.events.filter((e) => e.kind === "outage").map((e) => e.siteId));
    let events = cur.events.filter((e) => e.until > next.t);
    let log = cur.log;
    const logNote = (text: string) => {
      log = [{ day: next.day, text: `${clockStr(next.t)} ${text}` }, ...log].slice(0, 14);
    };
    if (events.length < cur.events.length) logNote("An event has ended.");
    const newFlightEvents: { event: "outage" | "crowd"; detail: Record<string, unknown> }[] = [];
    next.sites = cur.sites.map((s) => {
      const load = Math.min(1.5, ev.sites.get(s.id)?.load ?? 0);
      const wear = Math.min(1, s.wear + (dt / (params.wearDaysIdle * 24)) * (1 + params.wearLoadFactor * load));
      const [r, ns] = rng(seed);
      seed = ns;
      if (r < params.outageChancePerHour * wear * wear * dt && !outageIds.has(s.id) && events.length < 3) {
        events = [...events, { kind: "outage", until: next.t + EVENT_HOURS, x: s.x, y: s.y, siteId: s.id, label: "Outage" }];
        logNote(`${SITES[s.type].label} at (${s.x},${s.y}) broke down (${Math.round(wear * 100)}% worn). Servicing prevents this.`);
        newFlightEvents.push({ event: "outage", detail: { siteId: s.id, x: s.x, y: s.y, wear } });
      }
      return { ...s, wear };
    });
    if (useEvents && events.length < 3) {
      const [r, s1] = rng(seed);
      const [pick, s2] = rng(s1);
      seed = s2;
      if (r < params.crowdChancePerHour * dt) {
        const pool = next.tiles.map((t, i) => ({ t, i })).filter(({ t }) => t.pop >= 1 && t.zone !== "industry");
        if (pool.length) {
          const { i } = pool[Math.floor(pick * pool.length)];
          events = [...events, { kind: "crowd", until: next.t + EVENT_HOURS, x: i % COLS, y: Math.floor(i / COLS), label: "Big crowd" }];
          logNote(`A crowd gathers near (${i % COLS},${Math.floor(i / COLS)}): traffic doubles there for ${EVENT_HOURS} hours.`);
          newFlightEvents.push({ event: "crowd", detail: { x: i % COLS, y: Math.floor(i / COLS) } });
        }
      }
    }
    next.events = events;
    next.log = log;
    next.seed = seed;
    if (hourBoundary) {
      next.recent = [...cur.recent, { income: ev.income, cost: ev.upkeep }].slice(-24);
      next.history = [...cur.history, { t: cur.t, income: ev.income, cost: ev.upkeep, traffic: ev.traffic, share: ev.share, mine: ev.satisfaction, rival }].slice(-72);
    }
    if (recorder) {
      recorder.recordTick({
        t: cur.t,
        cash: next.cash,
        pop: next.tiles.reduce((a, t) => a + t.pop, 0),
        share: ev.share,
        sat: ev.satisfaction,
        hap: ev.happiness,
        rival,
        demand: demandScale(cur.t),
        income: ev.income,
        cost: ev.upkeep,
        net: ev.net,
        parts: { ...ev.parts },
        sites: cur.sites.length,
        events: events.length,
        stage,
      });
      for (const fe of newFlightEvents) recorder.recordEvent({ t: next.t, event: fe.event, detail: fe.detail });
      for (const fault of checkStepInvariants({ before: cur, after: next, ev, dt })) {
        recorder.recordFault({ t: next.t, invariantId: fault.id, message: fault.message, data: fault.data });
      }
    }
    const popNow = next.tiles.reduce((a, t) => a + t.pop, 0);
    if (next.cash < 0) cur = note({ ...next, cash: 0, status: "lost" }, "You ran out of cash.");
    else if (popNow < 1) cur = note({ ...next, status: "lost" }, "Everyone switched to the rival.");
    else cur = next;
  }
  return cur;
}

export type Verdict = "thriving" | "stable" | "profitable-shrinking" | "growing-burning" | "declining" | "insolvent";

export interface Outlook {
  verdict: Verdict;
  label: string;
  insolventInDays: number | null;
  valueNow: number;
  valueLater: number;
  shareNow: number;
  shareLater: number;
  horizonDays: number;
}

export const OUTLOOK_DAYS = 20;
const companyValue = (g: GameState) => g.cash + g.sites.reduce((a, s) => a + SITES[s.type].cost * params.sellRefund * (1 - 0.5 * s.wear), 0);

/** Runs the world model forward with no further actions and describes where the company is heading. */
export function outlook(g: GameState): Outlook {
  const horizon = OUTLOOK_DAYS;
  const now = evaluate(g);
  const valueNow = companyValue(g);
  let cur = g;
  let insolvent: number | null = null;
  for (let d = 0; d < horizon && cur.status === "playing"; d++) {
    cur = advance(cur, 24, { events: false });
    if (cur.status === "lost") insolvent = d + 1;
  }
  const later = evaluate(cur);
  const valueLater = cur.status === "lost" ? 0 : companyValue(cur);
  const tol = (x: number) => Math.abs(x) * 0.005;
  const vTrend = valueLater - valueNow;
  const sTrend = later.population - now.population;
  const up = (d: number, base: number) => d > tol(base);
  const down = (d: number, base: number) => d < -tol(base);
  let verdict: Verdict;
  let label: string;
  if (insolvent !== null) {
    verdict = "insolvent";
    label = `Heading for insolvency in about ${insolvent} ${insolvent === 1 ? "day" : "days"}`;
  } else if (up(vTrend, valueNow) && up(sTrend, now.population)) {
    verdict = "thriving";
    label = "Thriving: richer and bigger";
  } else if (up(vTrend, valueNow) && down(sTrend, now.population)) {
    verdict = "profitable-shrinking";
    label = "Profitable but losing customers";
  } else if (down(vTrend, valueNow) && up(sTrend, now.population)) {
    verdict = "growing-burning";
    label = "Growing, but burning cash";
  } else if (down(vTrend, valueNow) || down(sTrend, now.population)) {
    verdict = "declining";
    label = "Declining";
  } else {
    verdict = "stable";
    label = "Stable";
  }
  return { verdict, label, insolventInDays: insolvent, valueNow, valueLater, shareNow: now.share, shareLater: later.share, horizonDays: horizon };
}

export { companyValue };
