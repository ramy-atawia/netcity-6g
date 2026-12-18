import { requireIdentity } from "../../../../cursor/identity";
import { sql } from "@/lib/db";
import { refuseCrossSiteWrite } from "@/lib/same-origin";

type SessionRow = {
  id: string;
  host_stage: string;
  seed: string | number;
  mode: string;
  game_stage: number;
  started_at: string | null;
  updated_at: string;
  summary: unknown;
};

function json(data: unknown, status = 200) {
  return Response.json(data, { status, headers: { "cache-control": "private, no-store" } });
}

/** List recent flight sessions for the signed-in viewer. */
export async function GET(request: Request) {
  const identity = await requireIdentity(request);
  if (identity instanceof Response) return identity;

  const url = new URL(request.url);
  const limit = Math.min(50, Math.max(1, Number(url.searchParams.get("limit") ?? "20") || 20));
  const stage = "simulated" in identity && identity.simulated ? "local" : identity.stage;

  const rows = await sql<SessionRow>(
    `select id, host_stage, seed, mode, game_stage, started_at, updated_at, summary
     from flight_sessions
     where owner_sub = $1 and host_stage = $2
     order by updated_at desc
     limit $3`,
    [identity.sub, stage, limit],
  );

  return json({
    sessions: rows.map((r) => ({
      id: r.id,
      hostStage: r.host_stage,
      seed: Number(r.seed),
      mode: r.mode,
      gameStage: r.game_stage,
      startedAt: r.started_at,
      updatedAt: r.updated_at,
      summary: r.summary,
    })),
  });
}

/** Upsert the current play session (auto-upload from the game client). */
export async function POST(request: Request) {
  const cross = refuseCrossSiteWrite(request);
  if (cross) return cross;

  const identity = await requireIdentity(request);
  if (identity instanceof Response) return identity;

  const MAX_BODY_BYTES = 400_000;
  const MAX_RECORDS = 2_500;
  const declared = Number(request.headers.get("content-length") ?? 0);
  if (declared > MAX_BODY_BYTES) return json({ error: "too_large" }, 413);

  let body: {
    id?: string;
    seed?: number;
    mode?: string;
    gameStage?: number;
    startedAt?: string;
    summary?: unknown;
    log?: unknown;
  };
  try {
    const raw = await request.text();
    if (raw.length > MAX_BODY_BYTES) return json({ error: "too_large" }, 413);
    body = JSON.parse(raw) as typeof body;
  } catch {
    return json({ error: "invalid_json" }, 400);
  }

  const id = typeof body.id === "string" && body.id.length > 0 && body.id.length < 80 ? body.id : null;
  if (!id) return json({ error: "missing_id" }, 400);
  if (!body.log || typeof body.log !== "object") return json({ error: "missing_log" }, 400);
  if (!body.summary || typeof body.summary !== "object") return json({ error: "missing_summary" }, 400);
  const records = (body.log as { records?: unknown }).records;
  if (Array.isArray(records) && records.length > MAX_RECORDS) return json({ error: "too_many_records" }, 413);

  const stage = "simulated" in identity && identity.simulated ? "local" : identity.stage;
  const seed = Number(body.seed ?? 0);
  const mode = typeof body.mode === "string" ? body.mode.slice(0, 32) : "standard";
  const gameStage = Number.isFinite(body.gameStage) ? Number(body.gameStage) : 4;
  const startedAt = typeof body.startedAt === "string" && body.startedAt ? body.startedAt : null;

  await sql(
    `insert into flight_sessions (id, owner_sub, host_stage, seed, mode, game_stage, started_at, updated_at, summary, log)
     values ($1, $2, $3, $4, $5, $6, $7, now(), $8::jsonb, $9::jsonb)
     on conflict (id) do update set
       seed = excluded.seed,
       mode = excluded.mode,
       game_stage = excluded.game_stage,
       started_at = coalesce(flight_sessions.started_at, excluded.started_at),
       updated_at = now(),
       summary = excluded.summary,
       log = excluded.log
     where flight_sessions.owner_sub = $2`,
    [id, identity.sub, stage, seed, mode, gameStage, startedAt, JSON.stringify(body.summary), JSON.stringify(body.log)],
  );

  return json({ ok: true, id, hostStage: stage });
}
