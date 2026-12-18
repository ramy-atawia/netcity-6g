import { requireIdentity } from "../../../../cursor/identity";
import { proxyTwin, rateLimitAsk } from "@/lib/twin-proxy";

type Ctx = { params: Promise<{ path: string[] }> };

async function handle(request: Request, ctx: Ctx) {
  const identity = await requireIdentity(request);
  if (identity instanceof Response) return identity;

  const { path } = await ctx.params;
  if (!path?.length) {
    return Response.json({ detail: "missing path" }, { status: 404 });
  }

  if (request.method === "POST" && path[0] === "advisor" && path[1] === "ask") {
    const blocked = rateLimitAsk(identity.sub);
    if (blocked) return Response.json({ detail: blocked }, { status: 429 });
  }

  return proxyTwin(request, path);
}

export const GET = handle;
export const POST = handle;
export const PATCH = handle;
export const DELETE = handle;
export const PUT = handle;
