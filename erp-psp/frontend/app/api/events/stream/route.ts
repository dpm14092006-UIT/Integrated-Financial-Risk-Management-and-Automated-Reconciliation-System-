import { cookies } from "next/headers";
import { SignJWT } from "jose";

const EVENTS_URL =
  process.env.INTERNAL_API_BASE_URL ??
  process.env.NEXT_PUBLIC_API_BASE_URL ??
  "http://localhost:8000";
const localAuthEnabled = process.env.NODE_ENV === "development" || process.env.SENTINEL_LOCAL_AUTH === "1";

export async function GET() {
  const token = cookies().get("psp_token")?.value;
  const authToken = token ?? (localAuthEnabled ? await createDevToken() : undefined);
  if (!authToken) return new Response(null, { status: 204 });

  let response: Response;
  try {
    response = await fetch(`${EVENTS_URL}/api/v1/events/stream`, {
      headers: { Authorization: `Bearer ${authToken}` },
      cache: "no-store",
    });
  } catch {
    return new Response(null, { status: 204 });
  }

  return new Response(response.body, {
    status: response.status,
    headers: {
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-cache",
      Connection: "keep-alive",
    },
  });
}

async function createDevToken() {
  const email = "finance@psp.vn";
  const secret = process.env.JWT_SECRET ?? "dev-secret";
  return new SignJWT({ email, role: "ADMIN" })
    .setProtectedHeader({ alg: process.env.JWT_ALGORITHM ?? "HS256" })
    .setSubject(email)
    .setIssuedAt()
    .setExpirationTime("8h")
    .sign(new TextEncoder().encode(secret));
}
