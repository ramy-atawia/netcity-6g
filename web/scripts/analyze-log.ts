#!/usr/bin/env node
/**
 * Summarize a downloaded NetCity flight log. Exit 1 if any model faults are present.
 * Usage: node --experimental-strip-types scripts/analyze-log.ts <file.json>
 */
import { readFileSync } from "node:fs";
import { formatFlightSummary, summarizeFlightLog, type FlightLog } from "../src/game/recorder.ts";

const path = process.argv[2];
if (!path) {
  console.error("Usage: node --experimental-strip-types scripts/analyze-log.ts <flight.json>");
  process.exit(2);
}

const log = JSON.parse(readFileSync(path, "utf8")) as FlightLog;
if (log.version !== 1 || !Array.isArray(log.records)) {
  console.error("Not a NetCity flight log v1");
  process.exit(2);
}

console.log(formatFlightSummary(log));
console.log("");

const ticks = log.records.filter((r) => r.kind === "tick");
const spark = (pick: (t: Extract<(typeof ticks)[number], { kind: "tick" }>) => number) => {
  if (ticks.length < 2) return "—";
  const step = Math.max(1, Math.floor(ticks.length / 40));
  const vals = ticks.filter((_, i) => i % step === 0 || i === ticks.length - 1).map(pick);
  const min = Math.min(...vals);
  const max = Math.max(...vals);
  const span = Math.max(1e-9, max - min);
  const bars = "▁▂▃▄▅▆▇█";
  return vals.map((v) => bars[Math.min(7, Math.floor(((v - min) / span) * 7))]!).join("");
};

console.log("cash   ", spark((t) => t.cash));
console.log("share  ", spark((t) => t.share));
console.log("rival  ", spark((t) => t.rival));
console.log("net    ", spark((t) => t.net));

const faults = log.records.filter((r) => r.kind === "fault");
const summary = summarizeFlightLog(log);
console.log("");
console.log(`faults in records: ${faults.length}; invariantFailures[]: ${log.invariantFailures?.length ?? 0}`);
if (faults.length || (log.invariantFailures?.length ?? 0) > 0 || summary.faults > 0) {
  console.error("FAIL: model faults present");
  process.exit(1);
}
console.log("OK: no model faults");
