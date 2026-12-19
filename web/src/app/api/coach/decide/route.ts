import { refuseCrossSiteWrite } from "@/lib/same-origin";
import { decideSemIfJs, ensureSemIfJsReady, semifJsStatus, type SemIfDecideBody } from "@/lib/semif-direct";

const SEMIF_BASE = (process.env.SEMIF_BASE_URL ?? "http://127.0.0.1:9876").replace(/\/$/, "");
const MAX_BODY_BYTES = 256_000;

function json(data: unknown, status = 200) {
  return Response.json(data, { status, headers: { "cache-control": "private, no-store" } });
}

async function tryLocalSemIf(path: string, init?: RequestInit): Promise<Response | null> {
  try {
    return await fetch(`${SEMIF_BASE}${path}`, {
      ...init,
      signal: AbortSignal.timeout(init?.method === "POST" ? 8_000 : 1_200),
    });
  } catch {
    return null;
  }
}

/** Prefer a local Python SemIf server when present; otherwise score in-process (published app). */
export async function POST(request: Request) {
  const cross = refuseCrossSiteWrite(request);
  if (cross) return cross;

  const raw = await request.arrayBuffer();
  if (raw.byteLength > MAX_BODY_BYTES) {
    return json({ error: "body_too_large", max_bytes: MAX_BODY_BYTES }, 413);
  }

  let body: unknown;
  try {
    body = JSON.parse(new TextDecoder().decode(raw));
  } catch {
    return json({ error: "invalid_json" }, 400);
  }

  if (!body || typeof body !== "object") return json({ error: "invalid_body" }, 400);
  const b = body as Record<string, unknown>;
  if (!b.state || typeof b.question !== "string" || !Array.isArray(b.options) || b.options.length < 2) {
    return json({ error: "need_state_question_options" }, 400);
  }

  const local = await tryLocalSemIf("/v1/decide", {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify(b),
  });
  if (local) {
    const text = await local.text();
    try {
      const data = JSON.parse(text);
      if (local.ok) return json(data);
    } catch {
      /* fall through to in-process */
    }
  }

  try {
    const decided = await decideSemIfJs(b as SemIfDecideBody);
    return json(decided);
  } catch (err) {
    return json(
      {
        error: "semif_js_failed",
        detail: err instanceof Error ? err.message : String(err),
        hint: "In-process SemIf scorer failed to load or score. Check server logs.",
      },
      503,
    );
  }
}

export async function GET() {
  const local = await tryLocalSemIf("/health");
  if (local?.ok) {
    try {
      const data = await local.json();
      return json({ semif: data, base: SEMIF_BASE, mode: "local-python" });
    } catch {
      /* fall through */
    }
  }

  // Kick off model warm-up so the first decide is faster.
  void ensureSemIfJsReady().catch(() => undefined);
  const status = semifJsStatus();
  return json(
    {
      semif: {
        ok: status.ok,
        engine: "semif-js-direct",
        model: status.model,
        ready: status.phase === "ready",
        phase: status.phase,
        detail: status.detail,
      },
      mode: "in-process",
    },
    status.ok ? 200 : 503,
  );
}
