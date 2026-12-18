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

export interface FlightSummary {
  records: number;
  ticks: number;
  actions: number;
  events: number;
  faults: number;
  builds: number;
  sells: number;
  services: number;
  restarts: number;
  firstT: number | null;
  lastT: number | null;
  cashStart: number | null;
  cashEnd: number | null;
  actionLines: string[];
}

/** Compact human-readable summary of a flight log (for copy/paste). */
export function summarizeFlightLog(log: FlightLog): FlightSummary {
  let ticks = 0;
  let actions = 0;
  let events = 0;
  let faults = 0;
  let builds = 0;
  let sells = 0;
  let services = 0;
  let restarts = 0;
  let firstT: number | null = null;
  let lastT: number | null = null;
  let cashStart: number | null = null;
  let cashEnd: number | null = null;
  const actionLines: string[] = [];

  for (const r of log.records) {
    if (firstT === null) firstT = r.t;
    lastT = r.t;
    if (r.kind === "tick") {
      ticks++;
      if (cashStart === null) cashStart = r.cash;
      cashEnd = r.cash;
    } else if (r.kind === "action") {
      actions++;
      if (r.action === "build") builds++;
      else if (r.action === "sell") sells++;
      else if (r.action === "service") services++;
      else if (r.action === "restart") restarts++;
      const detail =
        r.action === "build"
          ? `${String(r.detail.type ?? "?")} at (${String(r.detail.x)},${String(r.detail.y)})`
          : r.action === "sell" || r.action === "service"
            ? `site ${String(r.detail.siteId ?? "?")} (${String(r.detail.type ?? "?")})`
            : "";
      actionLines.push(
        `t=${r.t.toFixed(2)} ${r.action}${detail ? ` ${detail}` : ""} cash ${Math.round(r.cashBefore)}→${Math.round(r.cashAfter)}`,
      );
    } else if (r.kind === "event") {
      events++;
      actionLines.push(`t=${r.t.toFixed(2)} event ${r.event} ${JSON.stringify(r.detail)}`);
    } else {
      faults++;
      actionLines.push(`t=${r.t.toFixed(2)} FAULT ${r.invariantId}: ${r.message}`);
    }
  }

  return {
    records: log.records.length,
    ticks,
    actions,
    events,
    faults,
    builds,
    sells,
    services,
    restarts,
    firstT,
    lastT,
    cashStart,
    cashEnd,
    actionLines,
  };
}

export function formatFlightSummary(log: FlightLog): string {
  const s = summarizeFlightLog(log);
  const hours = s.firstT !== null && s.lastT !== null ? (s.lastT - s.firstT).toFixed(1) : "?";
  const lines = [
    `NetCity flight log v${log.version}`,
    `mode=${log.mode} stage=${log.stage} seed=${log.seed} params=${log.paramsHash}`,
    `started=${log.startedAt || "(not stamped)"}`,
    `records=${s.records} (ticks=${s.ticks} actions=${s.actions} events=${s.events} faults=${s.faults})`,
    `span≈${hours}h  cash ${s.cashStart ?? "?"} → ${s.cashEnd ?? "?"}`,
    `builds=${s.builds} sells=${s.sells} services=${s.services} restarts=${s.restarts}`,
    "",
    "Actions & events:",
    ...(s.actionLines.length ? s.actionLines : ["(none)"]),
  ];
  return lines.join("\n");
}

/** Trigger a browser download of the JSON flight log. Call from a click handler only. */
export function downloadFlightLog(log: FlightLog, filename?: string): void {
  const stamp = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
  const name = filename ?? `netcity-flight-${stamp}.json`;
  const blob = new Blob([JSON.stringify(log, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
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
      // Prefer an existing stamp; only call Date when exporting a non-empty session (click/handler path).
      if (!startedAt && count > 0) stampStart();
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
