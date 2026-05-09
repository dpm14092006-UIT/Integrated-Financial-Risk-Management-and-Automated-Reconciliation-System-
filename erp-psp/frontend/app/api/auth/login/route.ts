import { cookies } from "next/headers";
import { NextResponse } from "next/server";

const AUTH_URL =
  process.env.INTERNAL_API_BASE_URL ??
  process.env.NEXT_PUBLIC_API_BASE_URL ??
  "http://localhost:8000";

export async function POST(request: Request) {
  const credentials = await request.json();

  const response = await fetch(`${AUTH_URL}/api/v1/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      username: credentials.email,
      password: credentials.password,
    }),
  });

  if (!response.ok) {
    return NextResponse.json({ message: "Unauthorized" }, { status: 401 });
  }

  const data = (await response.json()) as { access_token: string };
  const token = data.access_token;
  const tokenPayload = token.split(".")[1] ?? "";
  const normalized = tokenPayload.replace(/-/g, "+").replace(/_/g, "/");
  const claims = JSON.parse(Buffer.from(normalized, "base64").toString("utf-8")) as {
    role?: string;
  };

  cookies().set({
    name: "psp_token",
    value: token,
    httpOnly: true,
    secure: process.env.COOKIE_SECURE === "true",
    sameSite: "lax",
    maxAge: 60 * 60 * 8,
    path: "/",
  });

  return NextResponse.json({ role: claims.role ?? "VIEWER" });
}
