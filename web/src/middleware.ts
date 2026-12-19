import { NextResponse, type NextRequest } from "next/server";
import { NETCITY_BUILD } from "@/lib/build-id";

export function middleware(request: NextRequest) {
  const { pathname, searchParams } = request.nextUrl;

  // iOS Safari caches the bare document URL hard; a new ?b= stamp forces a miss.
  if (pathname === "/" && searchParams.get("b") !== NETCITY_BUILD) {
    const url = request.nextUrl.clone();
    url.searchParams.set("b", NETCITY_BUILD);
    const redirect = NextResponse.redirect(url);
    redirect.headers.set("Cache-Control", "private, no-cache, no-store, must-revalidate");
    redirect.headers.set("Pragma", "no-cache");
    return redirect;
  }

  const response = NextResponse.next();
  if (pathname === "/" || pathname === "") {
    response.headers.set("Cache-Control", "private, no-cache, no-store, must-revalidate");
    response.headers.set("Pragma", "no-cache");
  }
  return response;
}

export const config = {
  matcher: ["/"],
};
