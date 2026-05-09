import { cookies } from "next/headers";
import { NextResponse } from "next/server";
import { jwtVerify } from "jose";

export async function GET() {
  const token = cookies().get("psp_token")?.value;
  if (!token) {
    return NextResponse.json({ user: null }, { status: 401 });
  }

  try {
    const secret = process.env.JWT_SECRET;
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
    return NextResponse.json({ user: null }, { status: 401 });
  }
}
