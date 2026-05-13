import { cookies } from "next/headers";

const EVENTS_URL =
  process.env.INTERNAL_API_BASE_URL ??
  process.env.NEXT_PUBLIC_API_BASE_URL ??
  "http://localhost:8001";

export async function GET() {
  const token = cookies().get("psp_token")?.value;
  if (!token) {
    return new Response(null, { status: 204 });
  }

  let response: Response;
  try {
    response = await fetch(`${EVENTS_URL}/api/v1/events/stream`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
      signal: AbortSignal.timeout(1500),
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
