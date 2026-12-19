/**
 * Build SemIf decision rows from live GameState.
 * Does not rank actions — SemIf chooses. Only lists engine-legal moves
 * (cash can cover the spend) plus wait, so Confirm never proposes a refused act.
 */
import {
  COLS,
  ROWS,
  SITES,
  evaluate,
  serviceCost,
  type GameState,
  type SiteType,
} from "./engine.ts";
import { params } from "./params.ts";

export type CoachAction =
  | { kind: "wait" }
  | { kind: "service"; siteId: number; type: SiteType; x: number; y: number; cost: number }
  | { kind: "build"; type: SiteType; x: number; y: number; cost: number }
  | { kind: "sell"; siteId: number; type: SiteType; x: number; y: number; refund: number };

export type CoachOption = {
  id: string;
  description: string;
  action: CoachAction;
};

export type CoachRequestPayload = {
  id: string;
  state: Record<string, unknown>;
  question: string;
  options: { id: string; description: string }[];
};

const CASH_BUFFER = 20_000;

function isLand(zone: string) {
  return zone !== "water";
}

function bestBuildTile(g: GameState, type: SiteType): { x: number; y: number } | null {
  const radius = SITES[type].radius;
  let best: { x: number; y: number; score: number } | null = null;
  for (let y = 0; y < ROWS; y++) {
    for (let x = 0; x < COLS; x++) {
      const tile = g.tiles[y * COLS + x];
      if (!tile || !isLand(tile.zone)) continue;
      if (g.sites.some((s) => s.x === x && s.y === y)) continue;
      let popNear = 0;
      for (let yy = 0; yy < ROWS; yy++) {
        for (let xx = 0; xx < COLS; xx++) {
          if (Math.hypot(xx - x, yy - y) <= radius) popNear += g.tiles[yy * COLS + xx]?.pop ?? 0;
        }
      }
      const score = popNear;
      if (!best || score > best.score) best = { x, y, score };
    }
  }
  return best ? { x: best.x, y: best.y } : null;
}

export function buildCoachOptions(g: GameState): CoachOption[] {
  const ev = evaluate(g);
  const options: CoachOption[] = [];

  options.push({
    id: "wait",
    description: "Wait and keep earning; do not spend this step.",
    action: { kind: "wait" },
  });

  for (const s of g.sites) {
    const cost = serviceCost(s.type);
    const down = !!ev.sites.get(s.id)?.down;
    if (!down && s.wear < 0.02) continue;
    if (g.cash < cost) continue;
    const id = `service_${s.id}`;
    options.push({
      id,
      description: down
        ? `Service DOWN ${SITES[s.type].label} at (${s.x},${s.y}) for $${cost.toLocaleString("en-US")} (wear ${Math.round(s.wear * 100)}%).`
        : `Service ${SITES[s.type].label} at (${s.x},${s.y}) for $${cost.toLocaleString("en-US")} (wear ${Math.round(s.wear * 100)}%).`,
      action: { kind: "service", siteId: s.id, type: s.type, x: s.x, y: s.y, cost },
    });
  }

  for (const type of ["small", "subthz", "macro"] as SiteType[]) {
    const cost = SITES[type].cost;
    if (g.cash < cost) continue;
    const tile = bestBuildTile(g, type);
    if (!tile) continue;
    const id = `build_${type}_${tile.x}_${tile.y}`;
    options.push({
      id,
      description: `Build a ${SITES[type].label.toLowerCase()} at (${tile.x},${tile.y}) for $${cost.toLocaleString("en-US")}.`,
      action: { kind: "build", type, x: tile.x, y: tile.y, cost },
    });
  }

  for (const s of g.sites.filter((q) => q.type === "macro")) {
    const refund = SITES.macro.cost * params.sellRefund * (1 - 0.5 * s.wear);
    const id = `sell_${s.id}`;
    options.push({
      id,
      description: `Sell macro at (${s.x},${s.y}) for about $${Math.round(refund).toLocaleString("en-US")} refund.`,
      action: { kind: "sell", siteId: s.id, type: s.type, x: s.x, y: s.y, refund },
    });
  }

  return options;
}

export function buildSemIfPayload(g: GameState, options: CoachOption[]): CoachRequestPayload {
  const ev = evaluate(g);
  const sites = g.sites.map((s) => {
    const se = ev.sites.get(s.id);
    return {
      id: s.id,
      type: s.type,
      x: s.x,
      y: s.y,
      wear: Math.round(s.wear * 1000) / 1000,
      down: !!se?.down,
      load: Math.round((se?.load ?? 0) * 1000) / 1000,
      service_cost: serviceCost(s.type),
      can_afford_service: g.cash >= serviceCost(s.type),
    };
  });

  const briefing = [
    `Cash on hand: $${Math.round(g.cash).toLocaleString("en-US")} (prefer keeping >= $${CASH_BUFFER.toLocaleString("en-US")} after spends).`,
    `Income $${Math.round(ev.income).toLocaleString("en-US")}/h, upkeep $${Math.round(ev.upkeep).toLocaleString("en-US")}/h, net $${Math.round(ev.net).toLocaleString("en-US")}/h.`,
    `Day ${g.day}, hour ${Math.round((g.t % 24) * 10) / 10}, population ${Math.round(ev.population)}, share ${Math.round(ev.share * 100)}%.`,
    ...sites.map((s) => {
      const status = s.down ? "DOWN" : `wear ${Math.round(s.wear * 100)}%`;
      const afford = s.can_afford_service ? "AFFORDABLE" : "CANNOT AFFORD SERVICE";
      return `Site ${s.id} ${s.type} at (${s.x},${s.y}): ${status}; service $${s.service_cost} → ${afford}.`;
    }),
    "Policy: never pick a spend you cannot pay; service DOWN or wear>=60% when affordable with buffer; if broke relative to service, wait or sell — do not build; with healthy cash and low wear prefer a small cell.",
  ].join("\n");

  return {
    id: `netcity-t${Math.floor(g.t)}`,
    state: {
      game: "NetCity",
      cash: g.cash,
      cash_buffer_target: CASH_BUFFER,
      income_per_hour: ev.income,
      upkeep_per_hour: ev.upkeep,
      net_per_hour: ev.net,
      day: g.day,
      t: g.t,
      population: ev.population,
      share: ev.share,
      sites,
      operator_briefing: briefing,
    },
    question:
      "Pick the single best next action for this NetCity operator. " +
      "Reject any option that costs more than current cash. " +
      "If a high-wear or DOWN site can be serviced while cash stays near the $20k buffer, choose that service. " +
      "If cash is too low for needed service, choose wait or sell — not build. " +
      "If the fleet is healthy and cash is strong, prefer build_small over build_macro.",
    options: options.map((o) => ({ id: o.id, description: o.description })),
  };
}
