"use client";

import { useEffect, useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import {
  downloadFlightLog,
  formatFlightSummary,
  summarizeFlightLog,
  type FlightLog,
  type FlightRecorder,
} from "./recorder";
import {
  agentPasteText,
  fetchCloudSession,
  listCloudSessions,
  type CloudSessionMeta,
  uploadFlightLog,
} from "./flight-upload";

type Props = {
  recorder: FlightRecorder | null;
  recordCount: number;
  sessionId: string;
};

export function DiagnosticsPanel({ recorder, recordCount, sessionId }: Props) {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState<"summary" | "agent" | null>(null);
  const [uploadStatus, setUploadStatus] = useState<string>("");
  const [cloud, setCloud] = useState<CloudSessionMeta[]>([]);
  const [loadingCloud, setLoadingCloud] = useState(false);

  // Only read the ring when the panel is open — exportLog must not run during prerender.
  const snapshot = useMemo(() => {
    if (!open || !recorder) return null;
    return recorder.exportLog();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- recordCount refreshes the ring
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

  const refreshCloud = async () => {
    setLoadingCloud(true);
    try {
      setCloud(await listCloudSessions());
    } finally {
      setLoadingCloud(false);
    }
  };

  useEffect(() => {
    if (open) void refreshCloud();
  }, [open]);

  const download = () => {
    if (!recorder) return;
    downloadFlightLog(recorder.exportLog());
  };

  const copySummary = async () => {
    if (!recorder) return;
    try {
      await navigator.clipboard.writeText(formatFlightSummary(recorder.exportLog()));
      setCopied("summary");
      setTimeout(() => setCopied(null), 2000);
    } catch {
      setCopied(null);
    }
  };

  const copyForAgent = async (log?: FlightLog) => {
    if (!recorder && !log) return;
    const payload = log ?? recorder!.exportLog();
    try {
      await navigator.clipboard.writeText(agentPasteText(payload));
      setCopied("agent");
      setTimeout(() => setCopied(null), 2500);
    } catch {
      setCopied(null);
    }
  };

  const uploadNow = async () => {
    if (!recorder) return;
    setUploadStatus("Uploading…");
    const r = await uploadFlightLog(recorder, sessionId);
    setUploadStatus(r.ok ? "Saved to your account" : `Upload failed: ${r.error}`);
    if (r.ok) void refreshCloud();
  };

  const loadCloudForAgent = async (id: string) => {
    const row = await fetchCloudSession(id);
    if (!row) {
      setUploadStatus("Could not load that session");
      return;
    }
    await copyForAgent(row.log);
  };

  return (
    <section aria-label="Flight log" className="rounded-xl border border-sky-500/40 bg-card p-3" data-testid="diagnostics">
      <button
        type="button"
        className="flex w-full items-center justify-between gap-2 rounded-lg border border-sky-400/50 bg-sky-400/10 px-3 py-2 text-left transition hover:bg-sky-400/20"
        aria-expanded={open}
        data-testid="diagnostics-toggle"
        onClick={() => setOpen((v) => !v)}
      >
        <span className="text-sm font-semibold text-sky-100">
          {open ? "Hide flight log" : "Open flight log"}
        </span>
        <span className="text-xs text-muted-foreground" data-testid="flight-count">
          {recordCount} records {open ? "▾" : "▸"}
        </span>
      </button>

      {open && summary && (
        <div className="mt-3 space-y-3 text-xs" data-testid="diagnostics-body">
          <p className="text-muted-foreground">
            Auto-saves every ~20s. Press <strong className="font-medium text-foreground">Copy for agent</strong>, then paste in chat so I can review what you did.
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
            <Button type="button" size="sm" onClick={() => void copyForAgent()} data-testid="copy-for-agent">
              {copied === "agent" ? "Copied — paste in chat" : "Copy for agent"}
            </Button>
            <Button type="button" size="sm" variant="outline" onClick={download} data-testid="download-flight">
              Download JSON
            </Button>
            <Button type="button" size="sm" variant="outline" onClick={() => void copySummary()} data-testid="copy-flight-summary">
              {copied === "summary" ? "Copied" : "Copy summary"}
            </Button>
            <Button type="button" size="sm" variant="outline" onClick={() => void uploadNow()} data-testid="upload-flight">
              Save now
            </Button>
          </div>
          {uploadStatus && (
            <p className="text-muted-foreground" data-testid="upload-status">
              {uploadStatus}
            </p>
          )}

          <div>
            <div className="mb-1 flex items-center justify-between gap-2">
              <span className="text-[10px] uppercase tracking-wide text-muted-foreground">Saved sessions</span>
              <button type="button" className="underline-offset-2 hover:underline" onClick={() => void refreshCloud()} disabled={loadingCloud}>
                {loadingCloud ? "Loading…" : "Refresh"}
              </button>
            </div>
            <ul className="max-h-28 space-y-1 overflow-y-auto" data-testid="cloud-sessions">
              {cloud.length === 0 ? (
                <li className="text-muted-foreground">(none yet — keep playing; uploads run automatically)</li>
              ) : (
                cloud.map((s) => {
                  const builds = typeof s.summary === "object" && s.summary && "builds" in s.summary ? Number(s.summary.builds) : 0;
                  const actions = typeof s.summary === "object" && s.summary && "actions" in s.summary ? Number(s.summary.actions) : 0;
                  return (
                    <li key={s.id} className="flex items-center justify-between gap-2 rounded border px-2 py-1">
                      <span className="truncate font-mono text-[11px] text-foreground/80">
                        {new Date(s.updatedAt).toLocaleString()} · {actions} actions · {builds} builds
                      </span>
                      <button
                        type="button"
                        className="shrink-0 underline-offset-2 hover:underline"
                        onClick={() => void loadCloudForAgent(s.id)}
                      >
                        Copy
                      </button>
                    </li>
                  );
                })
              )}
            </ul>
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
