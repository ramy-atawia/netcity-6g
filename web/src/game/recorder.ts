/**
 * Flight recorder: append-only ring buffer of ticks, actions, and events.
 * Held outside GameState so outlook() simulations and save/load do not corrupt or duplicate logs.
 */
import { DEFAULT_PARAMS, type Params } from "./params.ts";

export const FLIGHT_LOG_VERSION = 1;
export const DEFAULT_RING_SIZE = 2_000;

export type FlightMode = "learn" | "standard" | "sandbox";
export type ActionKind = "build" | "sell" | "service" | "restart";
export type EventKind = "crowd" | "outage" | "stage-unlock";

export type FlightRecord =
  | {
      kind: "tick";
      t: number;
      cash: number;
      pop: number;
      share: number;
      sat: number;
      hap: number;
      rival: number;
      demand: number;
      income: number;
      cost: number;
      net: number;
      parts: { overhead: number; upkeep: number; energy: number; maintenance: number };
      sites: number;
      events: number;
      stage: number;
    }
  | {
      kind: "action";
      t: number;
      action: ActionKind;
      detail: Record<string, unknown>;
      cashBefore: number;
      cashAfter: number;
    }
  | {
      kind: "event";
      t: number;
      event: EventKind;
      detail: Record<string, unknown>;
    }
  | {
      kind: "fault";
      t: number;
      invariantId: string;
      message: string;
      data?: unknown;
    };

export interface FlightLog {
  version: typeof FLIGHT_LOG_VERSION;
  seed: number;
  stage: number;
  mode: FlightMode;
  paramsHash: string;
  startedAt: string;
  records: FlightRecord[];
  invariantFailures: Extract<FlightRecord, { kind: "fault" }>[];
}

export interface FlightRecorderMeta {
  seed: number;
  stage?: number;
  mode?: FlightMode;
  params?: Params;
  capacity?: number;
}

export interface FlightRecorder {
  /** How many records are currently in the ring (≤ capacity). */
  size(): number;
  /** Total records ever written (grows past capacity when the ring wraps). */
  written(): number;
  reset(meta: FlightRecorderMeta): void;
  recordTick(rec: Omit<Extract<FlightRecord, { kind: "tick" }>, "kind">): void;
  recordAction(rec: Omit<Extract<FlightRecord, { kind: "action" }>, "kind">): void;
  recordEvent(rec: Omit<Extract<FlightRecord, { kind: "event" }>, "kind">): void;
  recordFault(rec: Omit<Extract<FlightRecord, { kind: "fault" }>, "kind">): void;
  /** Snapshot suitable for download / analyze-log. */
  exportLog(): FlightLog;
  /** Last N records newest-last (for UI). */
  recent(n?: number): FlightRecord[];
}

function hashParams(p: Params): string {
  const raw = JSON.stringify(p);
  let h = 2166136261;
  for (let i = 0; i < raw.length; i++) {
    h ^= raw.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return (h >>> 0).toString(16).padStart(8, "0");
}

export function createFlightRecorder(meta: FlightRecorderMeta = { seed: 0 }): FlightRecorder {
  const capacity = meta.capacity ?? DEFAULT_RING_SIZE;
  const ring: FlightRecord[] = [];
  let start = 0;
  let count = 0;
  let writtenCount = 0;
  let seed = meta.seed;
  let stage = meta.stage ?? 4;
  let mode: FlightMode = meta.mode ?? "standard";
  let paramsHash = hashParams(meta.params ?? DEFAULT_PARAMS);
  // Do not call new Date() at construction — Next.js prerender forbids wall-clock reads in Client Components.
  let startedAt = "";
  const faults: Extract<FlightRecord, { kind: "fault" }>[] = [];

  const stampStart = () => {
    if (!startedAt) startedAt = new Date().toISOString();
  };

  const push = (rec: FlightRecord) => {
    stampStart();
    if (count < capacity) {
      ring[(start + count) % capacity] = rec;
      count++;
    } else {
      ring[start] = rec;
      start = (start + 1) % capacity;
    }
    writtenCount++;
  };
  const snapshot = (): FlightRecord[] => {
    const out: FlightRecord[] = [];
    for (let i = 0; i < count; i++) out.push(ring[(start + i) % capacity]!);
    return out;
  };

  return {
    size: () => count,
    written: () => writtenCount,
    reset(next) {
      seed = next.seed;
      stage = next.stage ?? 4;
      mode = next.mode ?? "standard";
      paramsHash = hashParams(next.params ?? DEFAULT_PARAMS);
      startedAt = "";
      start = 0;
      count = 0;
      writtenCount = 0;
      faults.length = 0;
      ring.length = 0;
    },
    recordTick(rec) {
      push({ kind: "tick", ...rec });
    },
    recordAction(rec) {
      push({ kind: "action", ...rec });
    },
    recordEvent(rec) {
      push({ kind: "event", ...rec });
    },
    recordFault(rec) {
      const fault = { kind: "fault" as const, ...rec };
      push(fault);
      faults.push(fault);
    },
    exportLog() {
      stampStart();
      const records = snapshot();
      return {
        version: FLIGHT_LOG_VERSION,
        seed,
        stage,
        mode,
        paramsHash,
        startedAt,
        records,
        invariantFailures: faults.slice(),
      };
    },
    recent(n = 20) {
      const all = snapshot();
      return all.slice(Math.max(0, all.length - n));
    },
  };
}
