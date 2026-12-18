import {
  formatFlightSummary,
  summarizeFlightLog,
  type FlightLog,
  type FlightRecorder,
} from "./recorder";

const SESSION_KEY = "netcity-flight-session-id";

export function getOrCreateSessionId(): string {
  try {
    const existing = sessionStorage.getItem(SESSION_KEY);
    if (existing) return existing;
  } catch {}
  const id =
    typeof crypto !== "undefined" && "randomUUID" in crypto
      ? crypto.randomUUID()
      : `s-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
  try {
    sessionStorage.setItem(SESSION_KEY, id);
  } catch {}
  return id;
}

export function resetSessionId(): string {
  try {
    sessionStorage.removeItem(SESSION_KEY);
  } catch {}
  return getOrCreateSessionId();
}

export type UploadResult = { ok: true; id: string } | { ok: false; error: string };

/** Push the current recorder snapshot to /api/flight-logs (upsert by session id). */
export async function uploadFlightLog(recorder: FlightRecorder, sessionId: string): Promise<UploadResult> {
  if (recorder.size() === 0) return { ok: false, error: "empty" };
  const log: FlightLog = recorder.exportLog();
  const summary = summarizeFlightLog(log);
  try {
    const res = await fetch("/api/flight-logs", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({
        id: sessionId,
        seed: log.seed,
        mode: log.mode,
        gameStage: log.stage,
        startedAt: log.startedAt || null,
        summary,
        log,
      }),
      keepalive: true,
    });
    if (!res.ok) {
      const text = await res.text().catch(() => "");
      return { ok: false, error: `http_${res.status}:${text.slice(0, 120)}` };
    }
    return { ok: true, id: sessionId };
  } catch (e) {
    return { ok: false, error: e instanceof Error ? e.message : "network" };
  }
}

export type CloudSessionMeta = {
  id: string;
  updatedAt: string;
  startedAt: string | null;
  summary: ReturnType<typeof summarizeFlightLog>;
};

export async function listCloudSessions(): Promise<CloudSessionMeta[]> {
  const res = await fetch("/api/flight-logs?limit=20", { headers: { accept: "application/json" } });
  if (!res.ok) return [];
  const data = (await res.json()) as { sessions?: CloudSessionMeta[] };
  return data.sessions ?? [];
}

export async function fetchCloudSession(id: string): Promise<{ log: FlightLog; summary: ReturnType<typeof summarizeFlightLog> } | null> {
  const res = await fetch(`/api/flight-logs/${encodeURIComponent(id)}`, { headers: { accept: "application/json" } });
  if (!res.ok) return null;
  const data = (await res.json()) as { log?: FlightLog; summary?: ReturnType<typeof summarizeFlightLog> };
  if (!data.log) return null;
  return { log: data.log, summary: data.summary ?? summarizeFlightLog(data.log) };
}

export function agentPasteText(log: FlightLog): string {
  return [
    "NetCity flight session for agent review",
    "```json",
    JSON.stringify(log),
    "```",
    "",
    formatFlightSummary(log),
  ].join("\n");
}
