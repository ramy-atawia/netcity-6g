/** Refuse cross-site state-changing requests when Sec-Fetch-Site is present. */
export function refuseCrossSiteWrite(request: Request): Response | null {
  const site = request.headers.get("sec-fetch-site");
  if (site === null) return null;
  if (site === "same-origin" || site === "none") return null;
  return Response.json({ error: "cross_site" }, { status: 403, headers: { "cache-control": "private, no-store" } });
}
