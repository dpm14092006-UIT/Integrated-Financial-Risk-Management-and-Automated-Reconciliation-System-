import { cookies } from "next/headers";
import { SignJWT } from "jose";

const API_URL =
  process.env.INTERNAL_API_BASE_URL ??
  process.env.NEXT_PUBLIC_API_BASE_URL ??
  "http://localhost:8000";
const localAuthEnabled = process.env.NODE_ENV === "development" || process.env.SENTINEL_LOCAL_AUTH === "1";

type RouteContext = {
  params: {
    path: string[];
  };
};

async function proxy(request: Request, context: RouteContext) {
  const token = cookies().get("psp_token")?.value;
  const sourceUrl = new URL(request.url);
  const upstreamUrl = new URL(`${API_URL}/api/v1/${context.params.path.join("/")}`);
  sourceUrl.searchParams.forEach((value, key) => upstreamUrl.searchParams.append(key, value));

  const headers = new Headers(request.headers);
  headers.delete("host");
  headers.delete("content-length");
  const authToken = token ?? (localAuthEnabled ? await createDevToken() : undefined);
  if (authToken) {
    headers.set("authorization", `Bearer ${authToken}`);
  }

  const method = request.method.toUpperCase();
  const hasBody = !["GET", "HEAD"].includes(method);
  let response = await fetch(upstreamUrl, {
    method,
    headers,
    body: hasBody ? await request.arrayBuffer() : undefined,
    cache: "no-store",
  });

  if (response.status === 401 && localAuthEnabled) {
    const retryHeaders = new Headers(headers);
    retryHeaders.set("authorization", `Bearer ${await createDevToken()}`);
    response = await fetch(upstreamUrl, {
      method,
      headers: retryHeaders,
      body: hasBody ? await request.arrayBuffer() : undefined,
      cache: "no-store",
    });
  }

  const responseHeaders = new Headers(response.headers);
  responseHeaders.delete("content-encoding");
  responseHeaders.delete("content-length");

  return new Response(response.body, {
    status: response.status,
    headers: responseHeaders,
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

export async function GET(request: Request, context: RouteContext) {
  return proxy(request, context);
}

export async function POST(request: Request, context: RouteContext) {
  return proxy(request, context);
}

export async function PATCH(request: Request, context: RouteContext) {
  return proxy(request, context);
}

export async function PUT(request: Request, context: RouteContext) {
  return proxy(request, context);
}

export async function DELETE(request: Request, context: RouteContext) {
  return proxy(request, context);
}
