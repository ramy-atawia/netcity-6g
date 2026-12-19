import { NextResponse, type NextRequest } from "next/server";
import { NETCITY_BUILD } from "@/lib/build-id";

/** iOS Safari ignores Cache-Control: no-cache on HTML; only no-store is reliable. */
const NO_STORE = "no-store";

function withNoStore(response: NextResponse) {
  response.headers.set("Cache-Control", NO_STORE);
  response.headers.set("Pragma", "no-cache");
  response.headers.set("Expires", "0");
  response.headers.set("Vary", "*");
  return response;
}

export function middleware(request: NextRequest) {
  const { pathname, searchParams } = request.nextUrl;

  // Prefer the never-cached /play path over a disk-cached `/`.
  if (pathname === "/") {
    const url = request.nextUrl.clone();
    url.pathname = "/play";
    url.searchParams.set("b", NETCITY_BUILD);
    return withNoStore(NextResponse.redirect(url));
  }

  if (pathname === "/play" && searchParams.get("b") !== NETCITY_BUILD) {
    const url = request.nextUrl.clone();
    url.searchParams.set("b", NETCITY_BUILD);
    return withNoStore(NextResponse.redirect(url));
  }

  if (pathname === "/play") {
    return withNoStore(NextResponse.next());
  }

  return NextResponse.next();
}

export const config = {
  matcher: ["/", "/play"],
};
