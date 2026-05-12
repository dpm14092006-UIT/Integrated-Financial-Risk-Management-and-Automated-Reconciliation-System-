import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

const protectedPaths = ["/finance", "/executive"];
const localAuthEnabled = process.env.NODE_ENV === "development" || process.env.SENTINEL_LOCAL_AUTH === "1";

export function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const isProtected = protectedPaths.some((path) => pathname.startsWith(path));
  if (!isProtected) return NextResponse.next();

  const token = request.cookies.get("psp_token")?.value;
  if (!token && localAuthEnabled) {
    return NextResponse.next();
  }
  if (!token || isExpiredJwt(token)) {
    const url = request.nextUrl.clone();
    url.pathname = "/auth";
    const response = NextResponse.redirect(url);
    response.cookies.delete("psp_token");
    return response;
  }

  return NextResponse.next();
}

function isExpiredJwt(token: string): boolean {
  try {
    const payload = token.split(".")[1];
    if (!payload) return true;
    const normalized = payload.replace(/-/g, "+").replace(/_/g, "/");
    const padded = normalized.padEnd(normalized.length + ((4 - normalized.length % 4) % 4), "=");
    const claims = JSON.parse(atob(padded)) as { exp?: number };
    return typeof claims.exp !== "number" || claims.exp <= Math.floor(Date.now() / 1000);
  } catch {
    return true;
  }
}

export const config = {
  matcher: ["/finance/:path*", "/executive/:path*"],
};
