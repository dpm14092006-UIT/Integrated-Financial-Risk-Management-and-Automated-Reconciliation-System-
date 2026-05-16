"use client";

import { useEffect, useMemo, useState } from "react";
import type React from "react";
import { AlertTriangle, CheckCircle2, GitMerge, RefreshCw, SplitSquareHorizontal } from "lucide-react";

type ReconRow = {
  id: string;
  txn_ref?: string | null;
  transaction_id?: string | null;
  statement_id: string;
  match_type: "MATCHED" | "PARTIAL" | "UNMATCHED" | "PENDING" | "PENDING_MANUAL";
  difference_amount: number;
  difference_reason?: string | null;
  bank?: string | null;
  amount?: number | null;
  currency?: string | null;
  resolved_by?: string | null;
  resolved_at?: string | null;
  created_at: string;
};

const statusTone: Record<string, string> = {
  MATCHED: "text-cfo-green bg-cfo-green-dim border-cfo-green/30",
  PARTIAL: "text-cfo-amber bg-cfo-amber-dim border-cfo-amber/30",
  UNMATCHED: "text-cfo-red bg-cfo-red-dim border-cfo-red/30",
  PENDING: "text-cfo-blue bg-cfo-blue-dim border-cfo-blue/30",
  PENDING_MANUAL: "text-cfo-amber bg-cfo-amber-dim border-cfo-amber/30",
};

function fmtNumber(value: number | null | undefined) {
  return new Intl.NumberFormat("vi-VN").format(Number(value ?? 0));
}

function fmtDate(value: string | null | undefined) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("vi-VN");
}

export default function ReconPage() {
  const [items, setItems] = useState<ReconRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await fetch("/api/v1/reconciliation/results", { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      setItems((await response.json()) as ReconRow[]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không tải được dữ liệu đối soát");
      setItems([]);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") void load();
    }, 30_000);
    return () => window.clearInterval(timer);
  }, []);

  const summary = useMemo(() => {
    const matched = items.filter((item) => item.match_type === "MATCHED").length;
    const partial = items.filter((item) => item.match_type === "PARTIAL").length;
    const unmatched = items.filter((item) => item.match_type === "UNMATCHED").length;
    const manual = items.filter((item) => item.match_type === "PENDING_MANUAL" || item.match_type === "PENDING").length;
    const total = items.length;
    return {
      matched,
      partial,
      unmatched,
      manual,
      total,
      rate: total ? ((matched / total) * 100).toFixed(1) : "0.0",
    };
  }, [items]);

  const attentionRows = useMemo(
    () => items.filter((item) => item.match_type !== "MATCHED").slice(0, 80),
    [items],
  );

  return (
    <>
      <div className="px-5 pt-4 pb-3 border-b border-cfo-border flex items-center gap-3 flex-shrink-0">
        <GitMerge size={18} className="text-cfo-teal" />
        <div>
          <div className="font-display text-[16px] font-medium text-cfo-text0">Reconciliation</div>
          <div className="text-[11px] text-cfo-text2 mt-0.5">Đối soát giao dịch giữa bank statement và transaction ledger</div>
        </div>
        <button className="ml-auto rounded border border-cfo-border px-3 py-2 text-[11px] text-cfo-text0 hover:bg-cfo-bg2 disabled:opacity-50" onClick={() => void load()} disabled={loading}>
          <RefreshCw size={13} className={loading ? "animate-spin" : ""} /> Refresh
        </button>
      </div>

      <div className="px-5 py-4 flex-1 overflow-auto grid gap-3.5">
        {error ? <div className="rounded border border-cfo-red/40 bg-cfo-red-dim px-3 py-2 text-[12px] text-cfo-red">Lỗi kết nối: {error}</div> : null}

        <div className="grid grid-cols-5 gap-3">
          <Metric icon={<CheckCircle2 size={15} />} label="Match rate" value={`${summary.rate}%`} tone="text-cfo-green" />
          <Metric label="Matched" value={fmtNumber(summary.matched)} tone="text-cfo-green" />
          <Metric icon={<SplitSquareHorizontal size={15} />} label="Partial" value={fmtNumber(summary.partial)} tone="text-cfo-amber" />
          <Metric icon={<AlertTriangle size={15} />} label="Unmatched" value={fmtNumber(summary.unmatched)} tone="text-cfo-red" />
          <Metric label="Manual queue" value={fmtNumber(summary.manual)} tone="text-cfo-blue" />
        </div>

        <section className="rounded border border-cfo-border bg-cfo-bg1 overflow-hidden">
          <div className="px-4 py-3 border-b border-cfo-border flex items-center gap-2">
            <div className="font-display text-[13px] font-medium text-cfo-text0">Danh sách cần xử lý</div>
            <span className="rounded bg-cfo-blue-dim px-2 py-0.5 text-[10px] text-cfo-blue">{attentionRows.length} dòng</span>
            <span className="ml-auto text-[10px] text-cfo-text2">Nguồn: /api/v1/reconciliation/results</span>
          </div>
          <div className="max-h-[calc(100vh-310px)] overflow-auto">
            <table className="w-full text-[11px]">
              <thead className="sticky top-0 bg-cfo-bg0 z-[1]">
                <tr>
                  <th className="tbl-head text-cfo-text2">Ref</th>
                  <th className="tbl-head text-cfo-text2">Bank</th>
                  <th className="tbl-head text-cfo-text2">Amount</th>
                  <th className="tbl-head text-cfo-text2">Status</th>
                  <th className="tbl-head text-cfo-text2">Difference</th>
                  <th className="tbl-head text-cfo-text2">Reason</th>
                  <th className="tbl-head text-cfo-text2">Created</th>
                </tr>
              </thead>
              <tbody>
                {attentionRows.length === 0 ? (
                  <tr><td colSpan={7} className="py-10 text-center text-cfo-text2">Không có dòng đối soát cần xử lý</td></tr>
                ) : attentionRows.map((item) => (
                  <tr key={item.id} className="border-t border-cfo-border hover:bg-cfo-bg2">
                    <td className="tbl-cell text-cfo-text0 font-medium">{item.txn_ref ?? item.transaction_id?.slice(0, 12) ?? item.statement_id.slice(0, 12)}</td>
                    <td className="tbl-cell text-cfo-text1">{item.bank ?? "—"}</td>
                    <td className="tbl-cell text-cfo-text1 tabular-nums">{fmtNumber(item.amount)} {item.currency ?? ""}</td>
                    <td className="tbl-cell"><span className={`rounded border px-2 py-1 text-[10px] ${statusTone[item.match_type] ?? statusTone.PENDING}`}>{item.match_type}</span></td>
                    <td className="tbl-cell text-cfo-amber tabular-nums">{fmtNumber(item.difference_amount)}</td>
                    <td className="tbl-cell text-cfo-text2">{item.difference_reason ?? "—"}</td>
                    <td className="tbl-cell text-cfo-text2">{fmtDate(item.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </>
  );
}

function Metric({ icon, label, value, tone }: { icon?: React.ReactNode; label: string; value: string; tone: string }) {
  return (
    <div className="rounded border border-cfo-border bg-cfo-bg1 px-4 py-3">
      <div className={`flex items-center gap-2 text-[10px] uppercase tracking-wide ${tone}`}>{icon}{label}</div>
      <div className="mt-2 font-display text-[24px] font-semibold text-cfo-text0">{value}</div>
    </div>
  );
}
