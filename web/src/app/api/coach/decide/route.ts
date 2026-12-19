import { refuseCrossSiteWrite } from "@/lib/same-origin";

const SEMIF_BASE = (process.env.SEMIF_BASE_URL ?? "http://127.0.0.1:9876").replace(/\/$/, "");

function json(data: unknown, status = 200) {
  return Response.json(data, { status, headers: { "cache-control": "private, no-store" } });
}

/** Proxy to the SemIf decision server only — no heuristic fallback. */
export async function POST(request: Request) {
  const cross = refuseCrossSiteWrite(request);
  if (cross) return cross;

  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return json({ error: "invalid_json" }, 400);
  }

  if (!body || typeof body !== "object") return json({ error: "invalid_body" }, 400);
  const b = body as Record<string, unknown>;
  if (!b.state || typeof b.question !== "string" || !Array.isArray(b.options) || b.options.length < 2) {
    return json({ error: "need_state_question_options" }, 400);
  }

  let upstream: Response;
  try {
    upstream = await fetch(`${SEMIF_BASE}/v1/decide`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(b),
      signal: AbortSignal.timeout(90_000),
    });
  } catch (err) {
    return json(
      {
        error: "semif_unreachable",
        detail: err instanceof Error ? err.message : String(err),
        hint: "Start scripts/semif/semif_server.py and set SEMIF_BASE_URL if needed.",
      },
      503,
    );
  }

  const text = await upstream.text();
  let data: unknown;
  try {
    data = JSON.parse(text);
  } catch {
    return json({ error: "semif_bad_response", detail: text.slice(0, 400) }, 502);
  }

  if (!upstream.ok) {
    return json({ error: "semif_error", status: upstream.status, detail: data }, 502);
  }

  return json(data);
}

export async function GET() {
  try {
    const r = await fetch(`${SEMIF_BASE}/health`, { signal: AbortSignal.timeout(5_000) });
    const data = await r.json();
    return json({ semif: data, base: SEMIF_BASE }, r.ok ? 200 : 503);
  } catch (err) {
    return json(
      {
        semif: { ok: false },
        base: SEMIF_BASE,
        detail: err instanceof Error ? err.message : String(err),
      },
      503,
    );
  }
}
