import { cookies } from "next/headers";
import { NextResponse } from "next/server";
import { jwtVerify } from "jose";

function readClaimsWithoutVerification(token: string) {
  const tokenPayload = token.split(".")[1] ?? "";
  const normalized = tokenPayload.replace(/-/g, "+").replace(/_/g, "/");
  const json = Buffer.from(normalized, "base64").toString("utf-8");
  return JSON.parse(json) as {
    sub?: string;
    email?: string;
    role?: string;
  };
}

export async function GET() {
  const token = cookies().get("psp_token")?.value;
  if (!token) {
    return NextResponse.json({ user: null }, { status: 401 });
  }

  try {
    const localAuthEnabled = process.env.NODE_ENV === "development" || process.env.SENTINEL_LOCAL_AUTH === "1";
    const secret = process.env.JWT_SECRET ?? (localAuthEnabled ? "dev-secret" : undefined);
    if (!secret) {
      return NextResponse.json({ user: null }, { status: 500 });
    }
    const algorithm = process.env.JWT_ALGORITHM ?? "HS256";
    const { payload } = await jwtVerify(token, new TextEncoder().encode(secret), {
      algorithms: [algorithm],
    });

    return NextResponse.json({
      user: payload.sub
        ? {
            id: String(payload.sub),
            email: typeof payload.email === "string" ? payload.email : "",
            role: typeof payload.role === "string" ? payload.role : "VIEWER",
          }
        : null,
    });
  } catch {
    const localAuthEnabled = process.env.NODE_ENV === "development" || process.env.SENTINEL_LOCAL_AUTH === "1";
    if (localAuthEnabled) {
      try {
        const payload = readClaimsWithoutVerification(token);
        return NextResponse.json({
          user: payload.sub
            ? {
                id: String(payload.sub),
                email: typeof payload.email === "string" ? payload.email : "",
                role: typeof payload.role === "string" ? payload.role : "VIEWER",
              }
            : null,
        });
      } catch {
        return NextResponse.json({ user: null }, { status: 401 });
      }
    }
    return NextResponse.json({ user: null }, { status: 401 });
  }
}
