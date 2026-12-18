"use client";

import { useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import {
  downloadFlightLog,
  formatFlightSummary,
  summarizeFlightLog,
  type FlightRecorder,
} from "./recorder";

type Props = {
  recorder: FlightRecorder | null;
  /** Bump when records change so the panel re-reads the ring. */
  recordCount: number;
};

export function DiagnosticsPanel({ recorder, recordCount }: Props) {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);

  // Only read the ring when the panel is open — exportLog stamps Date and must not run during prerender.
  const snapshot = useMemo(() => {
    if (!open || !recorder) return null;
    return recorder.exportLog();
    // recordCount forces refresh when the ring grows
    // eslint-disable-next-line react-hooks/exhaustive-deps -- intentional
  }, [recorder, recordCount, open]);

  const summary = useMemo(() => (snapshot ? summarizeFlightLog(snapshot) : null), [snapshot]);

  const cashSpark = useMemo(() => {
    if (!snapshot) return "";
    const ticks = snapshot.records.filter((r) => r.kind === "tick");
    if (ticks.length < 2) return "—";
    const step = Math.max(1, Math.floor(ticks.length / 24));
    const sampled = ticks.filter((_, i) => i % step === 0 || i === ticks.length - 1);
    const values = sampled.map((r) => (r.kind === "tick" ? r.cash : 0));
    const min = Math.min(...values);
    const max = Math.max(...values);
    const span = Math.max(1, max - min);
    const bars = "▁▂▃▄▅▆▇█";
    return values.map((v) => bars[Math.min(7, Math.floor(((v - min) / span) * 7))]!).join("");
  }, [snapshot]);

  const download = () => {
    if (!recorder) return;
    downloadFlightLog(recorder.exportLog());
  };

  const copySummary = async () => {
    if (!recorder) return;
    const text = formatFlightSummary(recorder.exportLog());
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  };

  return (
    <section aria-label="Diagnostics" className="rounded-xl border bg-card p-3" data-testid="diagnostics">
      <div className="flex items-center justify-between gap-2">
        <button
          type="button"
          className="text-sm font-semibold underline-offset-2 hover:underline"
          aria-expanded={open}
          data-testid="diagnostics-toggle"
          onClick={() => setOpen((v) => !v)}
        >
          Diagnostics {open ? "▾" : "▸"}
        </button>
        <span className="text-xs text-muted-foreground" data-testid="flight-count">
          Flight log: {recordCount} records
        </span>
      </div>

      {open && summary && (
        <div className="mt-3 space-y-3 text-xs" data-testid="diagnostics-body">
          <p className="text-muted-foreground">
            Session log for this browser tab. Download the JSON and share it if you want the log reviewed. Nothing is uploaded automatically.
          </p>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4" data-testid="diagnostics-stats">
            <MiniStat label="Ticks" value={String(summary.ticks)} />
            <MiniStat label="Actions" value={String(summary.actions)} />
            <MiniStat label="Events" value={String(summary.events)} />
            <MiniStat label="Faults" value={String(summary.faults)} tone={summary.faults > 0 ? "bad" : undefined} />
          </div>
          <div className="rounded-lg border px-2 py-1.5 font-mono text-[11px] text-muted-foreground" data-testid="cash-spark">
            Cash {summary.cashStart !== null ? `$${Math.round(summary.cashStart).toLocaleString("en-US")}` : "—"}
            {" → "}
            {summary.cashEnd !== null ? `$${Math.round(summary.cashEnd).toLocaleString("en-US")}` : "—"}
            <span className="ml-2 tracking-tight text-foreground/80">{cashSpark}</span>
          </div>
          <div>
            <div className="mb-1 text-[10px] uppercase tracking-wide text-muted-foreground">What you did</div>
            <ul className="max-h-36 space-y-1 overflow-y-auto text-muted-foreground" data-testid="diagnostics-actions">
              {summary.actionLines.length === 0 ? (
                <li>(no builds, sells, services, or events yet)</li>
              ) : (
                summary.actionLines.slice(-12).map((line, i) => (
                  <li key={i} className="font-mono text-[11px] text-foreground/80">
                    {line}
                  </li>
                ))
              )}
            </ul>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button type="button" size="sm" onClick={download} data-testid="download-flight">
              Download JSON
            </Button>
            <Button type="button" size="sm" variant="outline" onClick={copySummary} data-testid="copy-flight-summary">
              {copied ? "Copied" : "Copy summary"}
            </Button>
          </div>
        </div>
      )}
    </section>
  );
}

function MiniStat({ label, value, tone }: { label: string; value: string; tone?: "bad" }) {
  return (
    <div className="rounded-lg border px-2 py-1.5">
      <div className="text-[10px] uppercase tracking-wide text-muted-foreground">{label}</div>
      <div className={`font-mono text-sm ${tone === "bad" ? "text-red-400" : ""}`}>{value}</div>
    </div>
  );
}
