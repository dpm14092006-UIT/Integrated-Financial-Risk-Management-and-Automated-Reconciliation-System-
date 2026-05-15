"use client";

import { useEffect, useMemo, useState, useCallback } from "react";
import {
  ShieldAlert, CheckCircle2, XCircle, RefreshCw,
  ArrowUpRight, ChevronRight, AlertTriangle, Info,
} from "lucide-react";
import { cn } from "../../../lib/cn";

// ─── Types ────────────────────────────────────────────────────────────────────

interface Txn {
  id: string;
  txn_ref: string;
  txn_date: string;
  amount: number;
  currency: string;
  channel: string;
  direction: string;
  counterparty_bank: string | null;
  counterparty_account: string | null;
  transaction_status: string;
  risk_status: string;
  workflow_status: string;
  compliance_status: string | null;
  risk_score: number | null;
  risk_reason_codes: string | null;
  raw_payload: string | null;
}

interface TxnsResp {
  total: number;
  items: Txn[];
}

interface RawPayload {
  from_entity?: string;
  to_entity?: string;
  payment_format?: string;
  is_cross_border?: boolean;
  fan_out_ratio?: number;
  bank_pair_freq?: number;
}

// ─── Helpers ──────────────────────────────────────────────────────────────────

function fmt(n: number): string {
  return new Intl.NumberFormat("vi-VN").format(n);
}

function fmtDate(iso: string): string {
  try {
    return new Date(iso).toLocaleDateString("vi-VN", { day: "2-digit", month: "2-digit", year: "2-digit" });
  } catch { return iso; }
}

function fmtTime(iso: string): string {
  try {
    return new Date(iso).toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" });
  } catch { return iso; }
}

function parseJson<T>(str: string | null): T | null {
  if (!str) return null;
  try { return JSON.parse(str) as T; } catch { return null; }
}

const REASON_CODE_LABELS: Record<string, string> = {
  AML_RISK_FLAG:        "Cờ chống rửa tiền AML",
  VELOCITY_ALERT:       "Cảnh báo tốc độ giao dịch",
  STRUCTURING_PATTERN:  "Mẫu cấu trúc đáng ngờ",
  HIGH_RISK_CHANNEL:    "Kênh rủi ro cao",
  UNUSUAL_PATTERN:      "Mẫu giao dịch bất thường",
};

const WF_LABEL: Record<string, { label: string; cls: string }> = {
  IN_WORKLIST:    { label: "Chờ xét duyệt", cls: "bg-amber-50 text-amber-700 border-amber-200" },
  AUTO_PROCESSED: { label: "Chờ xét duyệt", cls: "bg-amber-50 text-amber-700 border-amber-200" },
  RESOLVED:       { label: "Đã duyệt",      cls: "bg-green-50 text-green-700 border-green-200" },
  CFO_REVIEW:     { label: "Chuyển CFO",    cls: "bg-purple-50 text-purple-700 border-purple-200" },
  ESCALATED:      { label: "Đã leo thang",  cls: "bg-red-50 text-red-700 border-red-200" },
};

// ─── Detail Panel ─────────────────────────────────────────────────────────────

function DetailPanel({
  txn,
  onClose,
  onApprove,
  onReject,
  processing,
}: {
  txn: Txn;
  onClose: () => void;
  onApprove: (id: string) => void;
  onReject: (id: string) => void;
  processing: boolean;
}) {
  const payload = parseJson<RawPayload>(txn.raw_payload);
  const reasonCodes = parseJson<string[]>(txn.risk_reason_codes) ?? [];
  const isDone = txn.workflow_status === "RESOLVED" || txn.workflow_status === "CFO_REVIEW" || txn.workflow_status === "ESCALATED";

  return (
    <div className="w-[320px] flex-shrink-0 border-l border-fin-border bg-fin-bg1 flex flex-col overflow-hidden">
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-fin-border">
        <div className="flex items-center gap-2">
          <ShieldAlert size={14} className="text-amber-500" />
          <span className="text-[12px] font-medium text-fin-text0">Chi tiết & Duyệt</span>
        </div>
        <button onClick={onClose} className="text-fin-text3 hover:text-fin-text0 transition-colors">
          <XCircle size={14} />
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-4 text-[11px]">
        {/* Summary */}
        <div className="bg-fin-bg0 rounded border border-fin-border p-3 space-y-1.5">
          <div className="flex justify-between">
            <span className="text-fin-text2">Mã GD</span>
            <span className="font-mono text-fin-text0 text-[10px]">{txn.txn_ref}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-fin-text2">Điểm rủi ro</span>
            <span className="font-bold text-amber-600 tabular-nums">
              {txn.risk_score?.toFixed(4) ?? "—"}
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-fin-text2">Số tiền</span>
            <span className="text-fin-text0 font-medium">{fmt(txn.amount)} {txn.currency}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-fin-text2">Kênh</span>
            <span className="text-fin-text0">{txn.channel}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-fin-text2">Hướng</span>
            <span className={txn.direction === "INBOUND" ? "text-green-600" : "text-amber-600"}>
              {txn.direction === "INBOUND" ? "← Vào" : "→ Ra"}
            </span>
          </div>
          {txn.counterparty_bank && (
            <div className="flex justify-between">
              <span className="text-fin-text2">Ngân hàng</span>
              <span className="text-fin-text0">{txn.counterparty_bank}</span>
            </div>
          )}
          {txn.counterparty_account && (
            <div className="flex justify-between">
              <span className="text-fin-text2">Tài khoản đối</span>
              <span className="font-mono text-fin-text1 text-[10px]">{txn.counterparty_account}</span>
            </div>
          )}
          {payload?.from_entity && (
            <div className="flex justify-between">
              <span className="text-fin-text2">Người gửi</span>
              <span className="text-fin-text0 truncate max-w-[140px]">{payload.from_entity}</span>
            </div>
          )}
          {payload?.to_entity && (
            <div className="flex justify-between">
              <span className="text-fin-text2">Người nhận</span>
              <span className="text-fin-text0 truncate max-w-[140px]">{payload.to_entity}</span>
            </div>
          )}
          {payload?.payment_format && (
            <div className="flex justify-between">
              <span className="text-fin-text2">Phương thức</span>
              <span className="text-fin-text0">{payload.payment_format}</span>
            </div>
          )}
          {payload?.is_cross_border !== undefined && (
            <div className="flex justify-between">
              <span className="text-fin-text2">Xuyên quốc gia</span>
              <span className={payload.is_cross_border ? "text-amber-600 font-medium" : "text-green-600"}>
                {payload.is_cross_border ? "Có" : "Không"}
              </span>
            </div>
          )}
          <div className="flex justify-between">
            <span className="text-fin-text2">Thời gian</span>
            <span className="text-fin-text1">{fmtDate(txn.txn_date)} {fmtTime(txn.txn_date)}</span>
          </div>
        </div>

        {/* Risk reason codes */}
        {reasonCodes.length > 0 && (
          <div>
            <div className="flex items-center gap-1.5 mb-2">
              <AlertTriangle size={11} className="text-amber-500" />
              <span className="text-[10px] font-semibold text-fin-text1 uppercase tracking-wide">Cảnh Báo Rủi Ro</span>
            </div>
            <div className="space-y-1">
              {reasonCodes.map((code) => (
                <div
                  key={code}
                  className="flex items-start gap-2 bg-amber-50 border border-amber-200 rounded px-2 py-1.5"
                >
                  <span className="w-1.5 h-1.5 rounded-full bg-amber-400 flex-shrink-0 mt-0.5" />
                  <div>
                    <div className="text-amber-700 text-[10px] font-medium">{code}</div>
                    {REASON_CODE_LABELS[code] && (
                      <div className="text-amber-600 text-[9px]">{REASON_CODE_LABELS[code]}</div>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Additional indicators */}
        {payload && (payload.fan_out_ratio != null || payload.bank_pair_freq != null) && (
          <div>
            <div className="flex items-center gap-1.5 mb-2">
              <Info size={11} className="text-blue-500" />
              <span className="text-[10px] font-semibold text-fin-text1 uppercase tracking-wide">Chỉ Số AI</span>
            </div>
            <div className="bg-fin-bg0 border border-fin-border rounded p-2.5 space-y-1.5">
              {payload.fan_out_ratio != null && (
                <div className="flex justify-between">
                  <span className="text-fin-text2">Tỷ lệ phân tán</span>
                  <span className={cn("tabular-nums font-medium text-[10px]", payload.fan_out_ratio > 0.7 ? "text-red-600" : "text-fin-text0")}>
                    {payload.fan_out_ratio.toFixed(4)}
                    {payload.fan_out_ratio > 0.7 && <span className="ml-1 text-red-500">▲ Cao</span>}
                  </span>
                </div>
              )}
              {payload.bank_pair_freq != null && (
                <div className="flex justify-between">
                  <span className="text-fin-text2">Tần suất cặp NH</span>
                  <span className={cn("tabular-nums font-medium text-[10px]", payload.bank_pair_freq > 4 ? "text-amber-600" : "text-fin-text0")}>
                    {payload.bank_pair_freq.toFixed(4)}
                  </span>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Workflow status */}
        {isDone && (
          <div className={cn(
            "rounded border px-3 py-2 text-[11px] font-medium text-center",
            WF_LABEL[txn.workflow_status]?.cls ?? "bg-gray-50 text-gray-600 border-gray-200"
          )}>
            {WF_LABEL[txn.workflow_status]?.label ?? txn.workflow_status}
          </div>
        )}
      </div>

      {/* Action buttons */}
      {!isDone && (
        <div className="p-4 border-t border-fin-border space-y-2 flex-shrink-0">
          <div className="text-[10px] text-fin-text2 mb-2">
            Duyệt để xác nhận giao dịch · Từ chối để chuyển CFO kiểm tra
          </div>
          <button
            onClick={() => onApprove(txn.id)}
            disabled={processing}
            className="w-full flex items-center justify-center gap-2 bg-green-600 hover:bg-green-700 disabled:opacity-50 text-white rounded py-2 text-[12px] font-medium transition-colors"
          >
            <CheckCircle2 size={14} />
            Duyệt giao dịch
          </button>
          <button
            onClick={() => onReject(txn.id)}
            disabled={processing}
            className="w-full flex items-center justify-center gap-2 bg-white hover:bg-red-50 disabled:opacity-50 text-red-600 border border-red-300 rounded py-2 text-[12px] font-medium transition-colors"
          >
            <ArrowUpRight size={14} />
            Từ chối → Chuyển CFO
          </button>
        </div>
      )}
    </div>
  );
}

// ─── Main Page ────────────────────────────────────────────────────────────────

export default function RiskReviewPage() {
  const [data, setData] = useState<TxnsResp | null>(null);
  const [loading, setLoading] = useState(false);
  const [selectedTxn, setSelectedTxn] = useState<Txn | null>(null);
  const [processing, setProcessing] = useState(false);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);
  const [tab, setTab] = useState<"PENDING" | "DONE">("PENDING");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const resp = await fetch("/api/v1/transactions?risk_level=MEDIUM&limit=200", { cache: "no-store" });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const json = (await resp.json()) as TxnsResp;
      setData(json);
    } catch {
      // silent
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const showToast = (msg: string, ok: boolean) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  const callReview = async (id: string, action: "APPROVE" | "REJECT") => {
    setProcessing(true);
    try {
      const resp = await fetch(`/api/v1/transactions/${id}/review`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action }),
      });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        throw new Error((err as { detail?: string }).detail ?? `HTTP ${resp.status}`);
      }
      const updated = (await resp.json()) as Txn;
      // Update local data
      setData((prev) => prev ? {
        ...prev,
        items: prev.items.map((t) => (t.id === id ? updated : t)),
      } : prev);
      setSelectedTxn(updated);
      const msg = action === "APPROVE"
        ? "Đã duyệt giao dịch — lưu vào hệ thống thành công"
        : "Đã từ chối — chuyển giao dịch lên CFO kiểm tra";
      showToast(msg, action === "APPROVE");
    } catch (e) {
      showToast(`Lỗi: ${(e as Error).message}`, false);
    } finally {
      setProcessing(false);
    }
  };

  const allItems = useMemo(() => data?.items ?? [], [data]);

  const pending = useMemo(
    () => allItems.filter((t) =>
      t.workflow_status === "IN_WORKLIST" ||
      t.workflow_status === "AUTO_PROCESSED" ||
      t.workflow_status === "SCORED" ||
      t.workflow_status === "NONE"
    ).sort((a, b) => (b.risk_score ?? 0) - (a.risk_score ?? 0)),
    [allItems]
  );

  const done = useMemo(
    () => allItems.filter((t) =>
      t.workflow_status === "RESOLVED" ||
      t.workflow_status === "CFO_REVIEW" ||
      t.workflow_status === "ESCALATED"
    ).sort((a, b) => (b.risk_score ?? 0) - (a.risk_score ?? 0)),
    [allItems]
  );

  const displayed = tab === "PENDING" ? pending : done;

  return (
    <div className="flex flex-col h-full bg-fin-bg0 overflow-hidden">
      {/* Header */}
      <div className="px-5 pt-4 pb-3 border-b border-fin-border flex items-center justify-between flex-shrink-0 bg-fin-bg1">
        <div className="flex items-center gap-3">
          <ShieldAlert size={18} className="text-amber-500" />
          <div>
            <div className="font-display text-[15px] font-semibold text-fin-text0">
              Xét duyệt giao dịch MEDIUM
            </div>
            <div className="text-[11px] text-fin-text2 mt-0.5">
              Kế toán trưởng xem xét — duyệt lưu DB · từ chối chuyển CFO
            </div>
          </div>
        </div>
        <button
          onClick={() => void load()}
          disabled={loading}
          className="flex items-center gap-1.5 text-[11px] text-fin-text2 hover:text-fin-text0 transition-colors"
        >
          <RefreshCw size={12} className={loading ? "animate-spin" : ""} />
          Làm mới
        </button>
      </div>

      {/* Toast */}
      {toast && (
        <div className={cn(
          "mx-4 mt-3 px-4 py-2.5 rounded border text-[11px] font-medium flex items-center gap-2 flex-shrink-0",
          toast.ok
            ? "bg-green-50 border-green-200 text-green-700"
            : "bg-red-50 border-red-200 text-red-700"
        )}>
          {toast.ok ? <CheckCircle2 size={13} /> : <XCircle size={13} />}
          {toast.msg}
        </div>
      )}

      {/* Stats bar */}
      <div className="px-5 py-2.5 border-b border-fin-border flex items-center gap-6 text-[11px] flex-shrink-0 bg-fin-bg1">
        <div className="flex items-center gap-1.5">
          <span className="w-2 h-2 rounded-full bg-amber-400" />
          <span className="text-fin-text2">Chờ duyệt:</span>
          <span className="font-semibold text-fin-text0">{pending.length}</span>
        </div>
        <div className="flex items-center gap-1.5">
          <span className="w-2 h-2 rounded-full bg-green-500" />
          <span className="text-fin-text2">Đã xử lý:</span>
          <span className="font-semibold text-fin-text0">{done.length}</span>
        </div>
        <div className="flex items-center gap-1.5">
          <span className="text-fin-text2">Tổng MEDIUM:</span>
          <span className="font-semibold text-fin-text0">{allItems.length}</span>
        </div>
      </div>

      {/* Main layout */}
      <div className="flex flex-1 overflow-hidden">
        {/* Table */}
        <div className="flex-1 flex flex-col overflow-hidden">
          {/* Tabs */}
          <div className="flex border-b border-fin-border px-4 gap-1 flex-shrink-0 bg-fin-bg1">
            {([["PENDING", `Chờ duyệt (${pending.length})`], ["DONE", `Đã xử lý (${done.length})`]] as const).map(([key, label]) => (
              <button
                key={key}
                onClick={() => setTab(key)}
                className={cn(
                  "px-3 py-2 text-[11px] font-medium border-b-2 transition-colors -mb-px",
                  tab === key
                    ? "border-fin-green-md text-fin-green-dk"
                    : "border-transparent text-fin-text2 hover:text-fin-text1"
                )}
              >
                {label}
              </button>
            ))}
          </div>

          {/* Table */}
          <div className="flex-1 overflow-y-auto">
            <table className="w-full text-[11px]">
              <thead className="sticky top-0 bg-fin-bg1 z-10">
                <tr className="border-b border-fin-border text-fin-text2 text-left">
                  <th className="px-4 py-2.5 font-medium">Điểm AI</th>
                  <th className="px-4 py-2.5 font-medium">Mã GD</th>
                  <th className="px-4 py-2.5 font-medium">Số tiền</th>
                  <th className="px-4 py-2.5 font-medium">Kênh</th>
                  <th className="px-4 py-2.5 font-medium">Hướng</th>
                  <th className="px-4 py-2.5 font-medium">Ngân hàng đối</th>
                  <th className="px-4 py-2.5 font-medium">Trạng thái</th>
                  <th className="px-4 py-2.5 font-medium text-right">Thời gian</th>
                </tr>
              </thead>
              <tbody>
                {displayed.length === 0 && (
                  <tr>
                    <td colSpan={8} className="px-4 py-12 text-center text-fin-text2">
                      {loading ? "Đang tải..." : tab === "PENDING" ? "Không có giao dịch nào chờ duyệt" : "Chưa có giao dịch nào được xử lý"}
                    </td>
                  </tr>
                )}
                {displayed.map((txn) => {
                  const isSelected = selectedTxn?.id === txn.id;
                  const wf = WF_LABEL[txn.workflow_status];
                  const reasonCodes = parseJson<string[]>(txn.risk_reason_codes) ?? [];

                  return (
                    <tr
                      key={txn.id}
                      onClick={() => setSelectedTxn((p) => p?.id === txn.id ? null : txn)}
                      className={cn(
                        "border-b border-fin-border cursor-pointer transition-colors",
                        isSelected
                          ? "bg-amber-50 border-l-2 border-l-amber-400"
                          : "hover:bg-fin-bg1"
                      )}
                    >
                      {/* Score */}
                      <td className="px-4 py-2.5">
                        <div className="flex items-center gap-1.5">
                          <div className="w-16 h-1.5 bg-gray-100 rounded-full overflow-hidden">
                            <div
                              className="h-full rounded-full bg-amber-400"
                              style={{ width: `${((txn.risk_score ?? 0) - 0.35) / 0.25 * 100}%` }}
                            />
                          </div>
                          <span className="text-amber-600 font-medium tabular-nums">
                            {txn.risk_score?.toFixed(4) ?? "—"}
                          </span>
                        </div>
                      </td>

                      {/* Ref */}
                      <td className="px-4 py-2.5">
                        <div className="font-mono text-fin-text0 text-[10px]">
                          {txn.txn_ref.length > 22 ? txn.txn_ref.slice(0, 22) + "…" : txn.txn_ref}
                        </div>
                        {reasonCodes.length > 0 && (
                          <div className="text-[9px] text-amber-500 mt-0.5">
                            {reasonCodes.slice(0, 2).join(", ")}
                            {reasonCodes.length > 2 && ` +${reasonCodes.length - 2}`}
                          </div>
                        )}
                      </td>

                      {/* Amount */}
                      <td className="px-4 py-2.5 tabular-nums font-medium text-fin-text0">
                        {fmt(txn.amount)}
                        <span className="ml-1 text-fin-text2 font-normal">{txn.currency}</span>
                      </td>

                      {/* Channel */}
                      <td className="px-4 py-2.5">
                        <span className={cn(
                          "text-[9px] px-1.5 py-0.5 rounded border",
                          txn.channel === "CRYPTO"
                            ? "bg-red-50 text-red-600 border-red-200"
                            : txn.channel === "EWALLET"
                            ? "bg-blue-50 text-blue-600 border-blue-200"
                            : "bg-gray-50 text-gray-600 border-gray-200"
                        )}>
                          {txn.channel}
                        </span>
                      </td>

                      {/* Direction */}
                      <td className="px-4 py-2.5">
                        <span className={txn.direction === "INBOUND" ? "text-green-600" : "text-amber-600"}>
                          {txn.direction === "INBOUND" ? "← Vào" : "→ Ra"}
                        </span>
                      </td>

                      {/* Bank */}
                      <td className="px-4 py-2.5 text-fin-text2">
                        {txn.counterparty_bank ?? "—"}
                      </td>

                      {/* Status */}
                      <td className="px-4 py-2.5">
                        <span className={cn(
                          "text-[9px] px-1.5 py-0.5 rounded border",
                          wf?.cls ?? "bg-gray-50 text-gray-600 border-gray-200"
                        )}>
                          {wf?.label ?? txn.workflow_status}
                        </span>
                      </td>

                      {/* Time */}
                      <td className="px-4 py-2.5 text-right">
                        <div className="flex items-center justify-end gap-1 text-fin-text2">
                          <div>
                            <div>{fmtDate(txn.txn_date)}</div>
                            <div className="text-[9px] opacity-70">{fmtTime(txn.txn_date)}</div>
                          </div>
                          <ChevronRight size={10} className={isSelected ? "text-amber-500" : "text-fin-text3"} />
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>

        {/* Detail panel */}
        {selectedTxn && (
          <DetailPanel
            txn={selectedTxn}
            onClose={() => setSelectedTxn(null)}
            onApprove={(id) => void callReview(id, "APPROVE")}
            onReject={(id) => void callReview(id, "REJECT")}
            processing={processing}
          />
        )}
      </div>
    </div>
  );
}
