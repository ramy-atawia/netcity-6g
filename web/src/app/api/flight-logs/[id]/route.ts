import { requireIdentity } from "../../../../../cursor/identity";
import { sql } from "@/lib/db";

type FullRow = {
  id: string;
  host_stage: string;
  seed: string | number;
  mode: string;
  game_stage: number;
  started_at: string | null;
  updated_at: string;
  summary: unknown;
  log: unknown;
};

function json(data: unknown, status = 200) {
  return Response.json(data, { status, headers: { "cache-control": "private, no-store" } });
}

/** Fetch one saved flight session (full log) for the signed-in viewer. */
export async function GET(request: Request, ctx: { params: Promise<{ id: string }> }) {
  const identity = await requireIdentity(request);
  if (identity instanceof Response) return identity;

  const { id } = await ctx.params;
  if (!id || id.length > 80) return json({ error: "not_found" }, 404);

  const stage = "simulated" in identity && identity.simulated ? "local" : identity.stage;
  const rows = await sql<FullRow>(
    `select id, host_stage, seed, mode, game_stage, started_at, updated_at, summary, log
     from flight_sessions
     where id = $1 and owner_sub = $2 and host_stage = $3
     limit 1`,
    [id, identity.sub, stage],
  );
  const row = rows[0];
  if (!row) return json({ error: "not_found" }, 404);

  return json({
    id: row.id,
    hostStage: row.host_stage,
    seed: Number(row.seed),
    mode: row.mode,
    gameStage: row.game_stage,
    startedAt: row.started_at,
    updatedAt: row.updated_at,
    summary: row.summary,
    log: row.log,
  });
}
