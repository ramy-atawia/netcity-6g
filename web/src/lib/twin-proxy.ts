import { ensureTwin, simUrl } from "../../scripts/start-twin.mjs";

const ASK_WINDOW_MS = 60_000;
const ASK_LIMIT = 3;
const asks = new Map<string, number[]>();

export function rateLimitAsk(key: string): string | null {
  const now = Date.now();
  const recent = (asks.get(key) ?? []).filter((t) => now - t < ASK_WINDOW_MS);
  if (recent.length >= ASK_LIMIT) {
    return "Too many advisor questions — try again in a minute";
  }
  recent.push(now);
  asks.set(key, recent);
  return null;
}

export async function proxyTwin(request: Request, path: string[]): Promise<Response> {
  try {
    await ensureTwin();
  } catch (err) {
    const msg = err instanceof Error ? err.message : "twin failed to start";
    console.error("ensureTwin:", msg);
    return Response.json({ detail: msg }, { status: 503 });
  }

  const url = new URL(request.url);
  const dest = `${simUrl()}/api/${path.map(encodeURIComponent).join("/")}${url.search}`;

  const headers = new Headers();
  for (const h of ["content-type", "accept", "sec-fetch-site"]) {
    const v = request.headers.get(h);
    if (v) headers.set(h, v);
  }

  const init: RequestInit & { duplex?: "half" } = {
    method: request.method,
    headers,
  };
  if (request.method !== "GET" && request.method !== "HEAD") {
    init.body = await request.arrayBuffer();
    init.duplex = "half";
  }

  const timeoutMs = path[0] === "advisor" && path[1] === "ask" ? 180_000 : 30_000;
  let upstream: Response;
  try {
    upstream = await fetch(dest, { ...init, signal: AbortSignal.timeout(timeoutMs) });
  } catch (err) {
    const msg = err instanceof Error ? err.message : "twin unreachable";
    return Response.json({ detail: msg }, { status: 502 });
  }

  const out = new Headers();
  for (const h of ["content-type", "cache-control"]) {
    const v = upstream.headers.get(h);
    if (v) out.set(h, v);
  }
  return new Response(upstream.body, { status: upstream.status, headers: out });
}
