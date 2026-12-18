import { COLS, ROWS, SITES, advance, build, evaluate, outlook, newGame, service, serviceCost, type GameState, type SiteType } from "./engine.ts";

export type Strategy = "idle" | "sensible" | "careless";

function act(g: GameState, strategy: Strategy): GameState {
  if (strategy === "idle") return g;
  if (strategy === "careless") {
    let bought = 0;
    for (let y = 0; y < ROWS && bought < 3; y++) {
      for (let x = 0; x < COLS && bought < 3; x++) {
        const r = build(g, "macro", x, y);
        if (r.ok) { g = r.state; bought++; }
      }
    }
    return g;
  }
  for (const s of g.sites) {
    if (s.wear > 0.6) {
      const r = service(g, s.id);
      if (r.ok && r.state.cash > 20_000) g = r.state;
    }
  }
  for (let k = 0; k < 3; k++) {
    const ev = evaluate(g);
    let best: { pay: number; state: GameState } | null = null;
    for (let y = 0; y < ROWS; y++) {
      for (let x = 0; x < COLS; x++) {
        for (const type of ["small", "subthz", "macro"] as SiteType[]) {
          const r = build(g, type, x, y);
          if (!r.ok) continue;
          if (g.sites.length >= 24) continue;
          if (g.cash - SITES[type].cost < 20_000 + g.sites.length * 2_000) continue;
          const e2 = evaluate(r.state);
          const pay = (e2.income - ev.income - (e2.upkeep - ev.upkeep)) / SITES[type].cost;
          if (pay > 0.0006 && (!best || pay > best.pay)) best = { pay, state: r.state };
        }
      }
    }
    if (!best) break;
    g = best.state;
  }
  return g;
}

export interface Run {
  strategy: Strategy;
  status: string;
  day: number;
  cash: number;
  pop: number;
  share: number;
  sites: number;
  verdict: string;
}

export function play(strategy: Strategy, days: number, g0: GameState = newGame()): Run {
  let g = g0;
  for (let h = 0; h < days * 24 && g.status === "playing"; h++) {
    if (strategy === "careless" || h % 12 === 0) g = act(g, strategy);
    g = advance(g, 1);
  }
  const e = evaluate(g);
  return { strategy, status: g.status, day: g.day, cash: Math.round(g.cash), pop: Math.round(e.population), share: Math.round(e.share * 100) / 100, sites: g.sites.length, verdict: g.status === "lost" ? "lost" : outlook(g).verdict };
}
export { serviceCost };
