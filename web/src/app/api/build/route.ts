import { NETCITY_BUILD } from "@/lib/build-id";

/**
 * Tiny uncacheable build stamp. iOS Safari often reuses a cached HTML shell;
 * the client can fetch this with cache: "no-store" to detect a newer deploy.
 */
export async function GET(request: Request) {
  const purge = new URL(request.url).searchParams.get("purge") === "1";
  const headers = new Headers({
    "content-type": "application/json; charset=utf-8",
    // Proven fix for iOS Safari document/API caching (no-cache alone is ignored).
    "cache-control": "no-store",
    pragma: "no-cache",
    expires: "0",
    vary: "*",
  });
  // Wipe HTTP cache for this origin once the phone actually reaches a new build.
  // Use "cache" only — not "*" — to avoid Safari executionContexts reload loops.
  if (purge) {
    headers.set("clear-site-data", '"cache"');
  }
  return new Response(JSON.stringify({ build: NETCITY_BUILD }), { status: 200, headers });
}
