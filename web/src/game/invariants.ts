/**
 * Model invariants: if these fail, the world model is wrong (not "you played badly").
 */
import { evaluate, type Evaluation, type GameState } from "./engine.ts";

export type InvariantFailure = {
  id: string;
  message: string;
  data?: unknown;
};

const near = (a: number, b: number, eps: number) => Math.abs(a - b) <= eps;

/** Run after a single advance step (no player action that tick). */
export function checkStepInvariants(args: {
  before: GameState;
  after: GameState;
  ev: Evaluation;
  dt: number;
}): InvariantFailure[] {
  const { before, after, ev, dt } = args;
  const faults: InvariantFailure[] = [];

  // I-cash-integral: cash only moves by net * dt when there was no build/sell/service this step.
  const expected = before.cash + ev.net * dt;
  const broke = expected < 0 && after.cash === 0;
  if (!broke && !near(after.cash, expected, 1e-4)) {
    faults.push({
      id: "I-cash-integral",
      message: `Cash did not follow income−cost (expected ${expected.toFixed(2)}, got ${after.cash.toFixed(2)})`,
      data: { expected, got: after.cash, net: ev.net, dt },
    });
  }

  // I-bounds on tiles / sites / share
  for (let i = 0; i < after.tiles.length; i++) {
    const t = after.tiles[i]!;
    if (t.pop < -1e-6) {
      faults.push({ id: "I-bounds", message: `Tile ${i} population is negative`, data: { pop: t.pop } });
      break;
    }
    if (t.sat < -1e-6 || t.sat > 1 + 1e-6) {
      faults.push({ id: "I-bounds", message: `Tile ${i} satisfaction out of range`, data: { sat: t.sat } });
      break;
    }
  }
  for (const s of after.sites) {
    if (s.wear < -1e-6 || s.wear > 1 + 1e-6) {
      faults.push({ id: "I-bounds", message: `Site ${s.id} wear out of range`, data: { wear: s.wear } });
      break;
    }
  }
  const afterEv = evaluate(after);
  if (afterEv.share < -1e-6 || afterEv.share > 1 + 1e-6) {
    faults.push({ id: "I-bounds", message: `Market share out of range`, data: { share: afterEv.share } });
  }

  // I-empty-load: no people ⇒ no site load
  if (afterEv.population < 1e-6) {
    for (const [id, se] of afterEv.sites) {
      if (se.load > 1e-6 && !se.down) {
        faults.push({
          id: "I-empty-load",
          message: `Empty town but site ${id} still has load`,
          data: { load: se.load },
        });
        break;
      }
    }
  }

  return faults;
}

/** I-outlook-pure: outlook must not mutate the live game (unit / probe). */
export function checkOutlookPure(before: GameState, after: GameState): InvariantFailure[] {
  const faults: InvariantFailure[] = [];
  if (before.cash !== after.cash || before.t !== after.t || before.seed !== after.seed || before.sites.length !== after.sites.length) {
    faults.push({
      id: "I-outlook-pure",
      message: "Outlook changed the live game state",
      data: {
        cash: [before.cash, after.cash],
        t: [before.t, after.t],
        seed: [before.seed, after.seed],
      },
    });
  }
  return faults;
}
