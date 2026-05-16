"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ArrowLeft, CheckCircle2, RefreshCw, ShieldCheck, ShieldX, XCircle } from "lucide-react";

import { cn } from "../../../lib/cn";

type ReviewAction = "ALL" | "APPROVE" | "REJECT";

interface ReviewedTxn {
  id: string;
  txn_ref: string;
  txn_date: string;
  amount: number;
  currency: string;
  channel: string;
  direction: string;
  counterparty_bank: string | null;
  merchant_code: string | null;
  transaction_status: string;
  workflow_status: string;
  compliance_status: string | null;
  risk_score: number | null;
  review_action: "REVIEW_APPROVE" | "REVIEW_REJECT";
  reviewed_by: string | null;
  reviewed_at: string | null;
  review_reason: string | null;
}

interface ReviewedResp {
  total: number;
  items: ReviewedTxn[];
}

function fmtAmount(amount: number, currency: string) {
  return new Intl.NumberFormat("vi-VN", {
    maximumFractionDigits: currency === "VND" ? 0 : 2,
  }).format(amount);
}

function fmtDate(value: string | null) {
  if (!value) return "—";
  return new Intl.DateTimeFormat("vi-VN", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

function riskLevel(score: number | null) {
  if (score == null) return "UNSCORED";
  if (score >= 0.99) return "CRITICAL";
  if (score >= 0.95) return "HIGH";
  if (score >= 0.85) return "MEDIUM";
  return "LOW";
}

export default function ReviewedTransactionsPage() {
  const [data, setData] = useState<ReviewedResp | null>(null);
  const [filter, setFilter] = useState<ReviewAction>(() => {
    if (typeof window === "undefined") return "ALL";
    const action = new URLSearchParams(window.location.search).get("action")?.toUpperCase();
    return action === "APPROVE" || action === "REJECT" ? action : "ALL";
  });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams({ limit: "500", offset: "0", action: filter });
      const resp = await fetch(`/api/v1/transactions/reviewed?${params}`, { cache: "no-store" });
      if (!resp.ok) throw new Error(`reviewed HTTP ${resp.status}`);
      setData((await resp.json()) as ReviewedResp);
      setError(null);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
    const next = filter === "ALL" ? "/executive/reviewed-transactions" : `/executive/reviewed-transactions?action=${filter}`;
    window.history.replaceState(null, "", next);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter]);

  const stats = useMemo(() => {
    const items = data?.items ?? [];
    return {
      total: data?.total ?? 0,
      approved: items.filter((txn) => txn.review_action === "REVIEW_APPROVE").length,
      rejected: items.filter((txn) => txn.review_action === "REVIEW_REJECT").length,
    };
  }, [data]);

  return (
    <div className="min-h-full bg-cfo-bg0 text-cfo-text0">
      <div className="border-b border-cfo-border px-6 py-5 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <Link href="/executive/transaction-monitor" className="p-2 rounded border border-cfo-border text-cfo-text1 hover:text-cfo-teal hover:border-cfo-teal">
            <ArrowLeft size={16} />
          </Link>
          <div>
            <h1 className="font-display text-[18px] font-semibold">Kho giao dịch đã review</h1>
            <p className="text-[12px] text-cfo-text2 mt-1">Lưu các giao dịch đã được CFO/Finance phê duyệt hoặc từ chối từ Transaction Monitor.</p>
          </div>
        </div>
        <button
          onClick={() => void load()}
          className="flex items-center gap-2 px-3 py-2 rounded border border-cfo-border text-[12px] text-cfo-text1 hover:text-cfo-teal hover:border-cfo-teal disabled:opacity-60"
          disabled={loading}
        >
          <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
          Refresh
        </button>
      </div>

      <div className="p-6 space-y-5">
        <div className="grid grid-cols-3 gap-4">
          <div className="rounded border border-cfo-border bg-cfo-bg1 p-4">
            <div className="text-[11px] uppercase tracking-wider text-cfo-text2">Tổng đã review</div>
            <div className="mt-2 text-3xl font-semibold">{stats.total}</div>
          </div>
          <div className="rounded border border-emerald-500/40 bg-emerald-500/10 p-4">
            <div className="flex items-center gap-2 text-[11px] uppercase tracking-wider text-emerald-300"><ShieldCheck size={14} /> Đã phê duyệt</div>
            <div className="mt-2 text-3xl font-semibold text-emerald-300">{stats.approved}</div>
          </div>
          <div className="rounded border border-red-500/40 bg-red-500/10 p-4">
            <div className="flex items-center gap-2 text-[11px] uppercase tracking-wider text-red-300"><ShieldX size={14} /> Đã từ chối</div>
            <div className="mt-2 text-3xl font-semibold text-red-300">{stats.rejected}</div>
          </div>
        </div>

        <div className="rounded border border-cfo-border bg-cfo-bg1 overflow-hidden">
          <div className="border-b border-cfo-border px-4 py-3 flex items-center justify-between">
            <div>
              <div className="font-semibold text-[14px]">Danh sách giao dịch duyệt/từ chối</div>
              <div className="text-[11px] text-cfo-text2">Chỉ hiển thị giao dịch có audit action REVIEW_APPROVE hoặc REVIEW_REJECT.</div>
            </div>
            <div className="flex rounded border border-cfo-border overflow-hidden text-[11px]">
              {(["ALL", "APPROVE", "REJECT"] as ReviewAction[]).map((action) => (
                <button
                  key={action}
                  onClick={() => setFilter(action)}
                  className={cn(
                    "px-3 py-2 border-r border-cfo-border last:border-r-0",
                    filter === action ? "bg-cfo-teal-dim text-cfo-teal" : "text-cfo-text2 hover:text-cfo-text0",
                  )}
                >
                  {action === "ALL" ? "Tất cả" : action === "APPROVE" ? "Phê duyệt" : "Từ chối"}
                </button>
              ))}
            </div>
          </div>

          {error ? (
            <div className="p-6 text-red-300">Không tải được dữ liệu: {error}</div>
          ) : !loading && (data?.items.length ?? 0) === 0 ? (
            <div className="p-10 text-center text-cfo-text2">
              <div className="text-cfo-text1 font-medium mb-1">Chưa có giao dịch đã review</div>
              <div>Hãy phê duyệt hoặc từ chối một giao dịch ở Transaction Monitor; giao dịch sẽ xuất hiện tại đây.</div>
            </div>
          ) : (
            <div className="max-h-[calc(100vh-315px)] overflow-auto">
              <table className="w-full text-left text-[12px]">
                <thead className="sticky top-0 bg-cfo-bg2 text-cfo-text2 border-b border-cfo-border">
                  <tr>
                    <th className="px-4 py-3 font-medium">Kết quả</th>
                    <th className="px-4 py-3 font-medium">Mã GD</th>
                    <th className="px-4 py-3 font-medium">Điểm AI</th>
                    <th className="px-4 py-3 font-medium">Số tiền</th>
                    <th className="px-4 py-3 font-medium">Kênh</th>
                    <th className="px-4 py-3 font-medium">Workflow hiện tại</th>
                    <th className="px-4 py-3 font-medium">Người review</th>
                    <th className="px-4 py-3 font-medium">Thời gian</th>
                    <th className="px-4 py-3 font-medium">Ghi chú</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-cfo-border">
                  {(data?.items ?? []).map((txn) => {
                    const approved = txn.review_action === "REVIEW_APPROVE";
                    return (
                      <tr key={txn.id} className="hover:bg-cfo-bg2/70">
                        <td className="px-4 py-3">
                          <span className={cn(
                            "inline-flex items-center gap-1 rounded border px-2 py-1 text-[11px]",
                            approved ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300" : "border-red-500/40 bg-red-500/10 text-red-300",
                          )}>
                            {approved ? <CheckCircle2 size={12} /> : <XCircle size={12} />}
                            {approved ? "PHÊ DUYỆT" : "TỪ CHỐI"}
                          </span>
                        </td>
                        <td className="px-4 py-3 font-mono text-cfo-text1">{txn.txn_ref}</td>
                        <td className="px-4 py-3">
                          <div className="font-semibold text-cfo-blue">{txn.risk_score == null ? "—" : txn.risk_score.toFixed(4)}</div>
                          <div className="text-[10px] text-cfo-text2">{riskLevel(txn.risk_score)}</div>
                        </td>
                        <td className="px-4 py-3 text-cfo-text1">{fmtAmount(txn.amount, txn.currency)} <span className="text-cfo-text2">{txn.currency}</span></td>
                        <td className="px-4 py-3">{txn.channel}</td>
                        <td className="px-4 py-3">
                          <div className="text-cfo-text1">{txn.workflow_status}</div>
                          <div className="text-[10px] text-cfo-text2">{txn.transaction_status}</div>
                        </td>
                        <td className="px-4 py-3">{txn.reviewed_by ?? "—"}</td>
                        <td className="px-4 py-3">{fmtDate(txn.reviewed_at)}</td>
                        <td className="px-4 py-3 max-w-[260px] truncate text-cfo-text2" title={txn.review_reason ?? ""}>{txn.review_reason ?? "—"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
