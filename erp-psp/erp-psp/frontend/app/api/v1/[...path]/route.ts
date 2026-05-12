import { cookies } from "next/headers";

const API_URL =
  process.env.INTERNAL_API_BASE_URL ??
  process.env.NEXT_PUBLIC_API_BASE_URL ??
  "http://localhost:8000";
const localFallbackEnabled = process.env.NODE_ENV === "development" || process.env.SENTINEL_LOCAL_AUTH === "1";

type RouteContext = {
  params: {
    path: string[];
  };
};

async function proxy(request: Request, context: RouteContext) {
  const token = cookies().get("psp_token")?.value;
  const sourceUrl = new URL(request.url);
  const path = context.params.path.join("/");
  const upstreamUrl = new URL(`${API_URL}/api/v1/${path}`);
  sourceUrl.searchParams.forEach((value, key) => upstreamUrl.searchParams.append(key, value));

  const headers = new Headers(request.headers);
  headers.delete("host");
  headers.delete("content-length");
  if (token) {
    headers.set("authorization", `Bearer ${token}`);
  }

  const method = request.method.toUpperCase();
  const hasBody = !["GET", "HEAD"].includes(method);
  let response: Response;
  try {
    response = await fetch(upstreamUrl, {
      method,
      headers,
      body: hasBody ? await request.arrayBuffer() : undefined,
      cache: "no-store",
    });
  } catch {
    const fallback = localFallback(request, path);
    if (fallback) return fallback;
    return Response.json({ detail: "Backend API is unavailable" }, { status: 503 });
  }

  if (response.status >= 500) {
    const fallback = localFallback(request, path);
    if (fallback) return fallback;
  }

  const responseHeaders = new Headers(response.headers);
  responseHeaders.delete("content-encoding");
  responseHeaders.delete("content-length");

  return new Response(response.body, {
    status: response.status,
    headers: responseHeaders,
  });
}

const mockBills = [
  { id: "bill-1", bill_ref: "VISA-2026-05", vendor_id: "visa", vendor_name: "Visa Network", amount: 72000000, currency: "VND", due_date: "2026-05-13", status: "PENDING" },
  { id: "bill-2", bill_ref: "MC-2026-05", vendor_id: "mc", vendor_name: "Mastercard", amount: 64000000, currency: "VND", due_date: "2026-05-16", status: "APPROVED" },
  { id: "bill-3", bill_ref: "VCB-MDR-041", vendor_id: "vcb", vendor_name: "Vietcombank", amount: 22500000, currency: "VND", due_date: "2026-05-20", status: "PAID" },
  { id: "bill-4", bill_ref: "AWS-ERP-0526", vendor_id: "aws", vendor_name: "Amazon Web Services", amount: 31800000, currency: "VND", due_date: "2026-05-22", status: "PENDING" },
];

const mockReconciliationResults = [
  {
    id: "recon-1",
    transaction_id: "txn-vcb-001",
    statement_id: "stmt-vcb-001",
    match_type: "UNMATCHED",
    difference_amount: 1850000,
    difference_reason: "Missing ledger reference",
    created_at: "2026-05-12T01:30:00.000Z",
    txn_ref: "VCB-250512-001",
    date: "2026-05-12",
    amount: 1850000,
    currency: "VND",
    bank: "VCB",
    description: "Merchant settlement pending GL posting",
  },
  {
    id: "recon-2",
    transaction_id: "txn-ctb-117",
    statement_id: "stmt-ctb-117",
    match_type: "PARTIAL",
    difference_amount: 420000,
    difference_reason: "Fee variance",
    created_at: "2026-05-12T01:45:00.000Z",
    txn_ref: "CTB-MDR-117",
    date: "2026-05-12",
    amount: 12420000,
    currency: "VND",
    bank: "CTB",
    description: "Card network fee partially matched",
  },
  {
    id: "recon-3",
    transaction_id: "txn-binance-031",
    statement_id: "stmt-binance-031",
    match_type: "PARTIAL",
    difference_amount: 38.5,
    difference_reason: "FX rounding",
    created_at: "2026-05-12T02:05:00.000Z",
    txn_ref: "BN-USDT-031",
    date: "2026-05-12",
    amount: 9250,
    currency: "USD",
    bank: "BINANCE",
    description: "USDT treasury sweep requires manual review",
  },
  {
    id: "recon-4",
    transaction_id: "txn-vcb-044",
    statement_id: "stmt-vcb-044",
    match_type: "MATCHED",
    difference_amount: 0,
    created_at: "2026-05-12T02:20:00.000Z",
    txn_ref: "VCB-250512-044",
    date: "2026-05-12",
    amount: 7600000,
    currency: "VND",
    bank: "VCB",
    description: "Invoice payment matched automatically",
  },
];

function localFallback(request: Request, path: string) {
  if (!localFallbackEnabled) return null;

  const method = request.method.toUpperCase();
  if (method === "GET" && path === "bills") {
    return Response.json(mockBills);
  }

  if (method === "GET" && path === "reconciliation/results") {
    const sourceUrl = new URL(request.url);
    const status = sourceUrl.searchParams.get("status");
    const rows = status
      ? mockReconciliationResults.filter((item) => item.match_type === status)
      : mockReconciliationResults;
    return Response.json(rows);
  }

  const resolveMatch = path.match(/^reconciliation\/([^/]+)\/resolve$/);
  if (method === "PATCH" && resolveMatch) {
    const item = mockReconciliationResults.find((row) => row.id === resolveMatch[1]);
    return Response.json({ ...(item ?? mockReconciliationResults[0]), resolved_at: new Date().toISOString() });
  }

  if (method === "POST" && path === "reconciliation/run") {
    return Response.json({
      matched: mockReconciliationResults.filter((item) => item.match_type === "MATCHED").length,
      partial: mockReconciliationResults.filter((item) => item.match_type === "PARTIAL").length,
      unmatched: mockReconciliationResults.filter((item) => item.match_type === "UNMATCHED").length,
      total: mockReconciliationResults.length,
      run_at: new Date().toISOString(),
    });
  }

  const approveMatch = path.match(/^bills\/([^/]+)\/approve$/);
  if (method === "PATCH" && approveMatch) {
    const bill = mockBills.find((item) => item.id === approveMatch[1]);
    return Response.json({ ...(bill ?? mockBills[0]), status: "APPROVED" });
  }

  const paidMatch = path.match(/^bills\/([^/]+)\/mark-paid$/);
  if (method === "PATCH" && paidMatch) {
    const bill = mockBills.find((item) => item.id === paidMatch[1]);
    return Response.json({ ...(bill ?? mockBills[0]), status: "PAID" });
  }

  if (method === "GET" && path === "reports/payment-forecast") {
    const sourceUrl = new URL(request.url);
    const days = Number(sourceUrl.searchParams.get("days") ?? 30);
    const buckets = Array.from({ length: Math.min(days, 30) }, (_, i) => ({
      date: `2026-05-${String(i + 10).padStart(2, "0")}`,
      amount: 12000000 + i * 2300000,
      count: 1 + (i % 3),
    }));
    return Response.json({
      days,
      buckets,
      total: buckets.reduce((sum, item) => sum + item.amount, 0),
    });
  }

  return null;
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
