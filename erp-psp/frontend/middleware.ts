import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

const protectedPaths = ["/finance", "/executive"];

export function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const isProtected = protectedPaths.some((path) => pathname.startsWith(path));
  if (!isProtected) return NextResponse.next();

  const token = request.cookies.get("psp_token")?.value;
  if (!token) {
    const url = request.nextUrl.clone();
    url.pathname = "/auth";
    return NextResponse.redirect(url);
  }

  return NextResponse.next();
}

export const config = {
  matcher: ["/finance/:path*", "/executive/:path*"],
};