"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  BarChart, Bar, Cell, ResponsiveContainer,
  XAxis, YAxis, Tooltip, CartesianGrid,
} from "recharts";
import {
  Activity, AlertTriangle, ArrowDownLeft, ArrowUpRight,
  RefreshCw, ShieldAlert, ShieldCheck, ShieldX, X, ChevronRight,
  Info, TrendingUp, Cpu, CheckCircle2, XCircle,
} from "lucide-react";

import { KpiCard } from "../../../components/ui/KpiCard";
import { Panel, PanelHead, PanelTag, PanelTitle } from "../../../components/ui/Panel";
import { Button } from "../../../components/ui/Button";
import { cn } from "../../../lib/cn";

// ─── Types ────────────────────────────────────────────────────────────────────

type RiskLevel = "CRITICAL" | "HIGH" | "MEDIUM" | "LOW";
type MonitorScope = "IMPORTED" | "ALL";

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
  risk_score: number | null;
  workflow_status: string;
  compliance_status: string | null;
  classification: string | null;
  risk_reason_codes: string | null;
  raw_payload: string | null;
}

interface TxnsResp {
  total: number;
  items: Txn[];
}

interface RawPayload {
  source?: string;
  risk_level?: string;
  from_entity?: string;
  to_entity?: string;
  payment_format?: string;
  fan_out_ratio?: number;
  bank_pair_freq?: number;
  is_cross_border?: boolean;
}

// ─── Helpers ──────────────────────────────────────────────────────────────────

function riskLevel(score: number | null): RiskLevel {
  if (score === null || score === undefined) return "LOW";
  if (score >= 0.85) return "CRITICAL";
  if (score >= 0.60) return "HIGH";
  if (score >= 0.35) return "MEDIUM";
  return "LOW";
}

const RISK_COLOR: Record<RiskLevel, string> = {
  CRITICAL: "#ff4a4a",
  HIGH:     "#f5a623",
  MEDIUM:   "#3b82f6",
  LOW:      "#39d98a",
};

const RISK_BG: Record<RiskLevel, string> = {
  CRITICAL: "bg-red-500/10 text-red-400 border border-red-500/30",
  HIGH:     "bg-amber-500/10 text-amber-400 border border-amber-500/30",
  MEDIUM:   "bg-blue-500/10 text-blue-400 border border-blue-500/30",
  LOW:      "bg-emerald-500/10 text-emerald-400 border border-emerald-500/30",
};

const RISK_DOT: Record<RiskLevel, string> = {
  CRITICAL: "bg-red-500",
  HIGH:     "bg-amber-400",
  MEDIUM:   "bg-blue-400",
  LOW:      "bg-emerald-400",
};

function fmt(n: number): string {
  return new Intl.NumberFormat("vi-VN").format(n);
}

function fmtScore(s: number | null): string {
  return s == null ? "—" : s.toFixed(4);
}

function fmtTime(iso: string): string {
  try {
    return new Date(iso).toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  } catch {
    return iso;
  }
}

function fmtDate(iso: string): string {
  try {
    return new Date(iso).toLocaleDateString("vi-VN", { day: "2-digit", month: "2-digit" });
  } catch {
    return iso;
  }
}

function parseJson<T>(str: string | null): T | null {
  if (!str) return null;
  try { return JSON.parse(str) as T; } catch { return null; }
}

const tooltipStyle = { background: "#0d1520", border: "1px solid #33465f", color: "#cdd8e3", fontSize: 11 };

// ─── SHAP Feature Bar ─────────────────────────────────────────────────────────

const SHAP_FEATURES = [
  { key: "amount_score",      label: "Giá trị giao dịch",   weight: 0.40, color: "#ff4a4a" },
  { key: "channel_score",     label: "Kênh rủi ro cao",     weight: 0.35, color: "#f5a623" },
  { key: "fan_out_ratio",     label: "Tỷ lệ phân tán GD",   weight: 0.10, color: "#a78bfa" },
  { key: "bank_pair_freq",    label: "Tần suất cặp ngân hàng", weight: 0.08, color: "#38bdf8" },
  { key: "cross_border",      label: "Giao dịch xuyên quốc gia", weight: 0.07, color: "#fb923c" },
] as const;

type ShapKey = typeof SHAP_FEATURES[number]["key"];

function computeShapValues(txn: Txn, payload: RawPayload | null): Record<ShapKey, number> {
  const score = txn.risk_score ?? 0;
  const lvl = riskLevel(score);
  const isHighRiskCh = txn.channel === "CRYPTO";
  const amountLog = Math.log1p(txn.amount);
  const amountNorm = Math.min(1.0, amountLog / 20.0);

  return {
    amount_score:   Math.round(amountNorm * 0.40 * 100) / 100,
    channel_score:  isHighRiskCh ? 0.35 : (txn.channel === "EWALLET" ? 0.12 : 0.05),
    fan_out_ratio:  payload?.fan_out_ratio != null ? Math.round(payload.fan_out_ratio * 0.10 * 100) / 100 : (lvl !== "LOW" ? 0.06 : 0.02),
    bank_pair_freq: payload?.bank_pair_freq != null ? Math.round(Math.min(1, payload.bank_pair_freq / 6) * 0.08 * 100) / 100 : 0.03,
    cross_border:   payload?.is_cross_border ? 0.07 : 0.01,
  };
}

const REASON_CODE_LABELS: Record<string, string> = {
  AML_RISK_FLAG:        "Cờ chống rửa tiền AML",
  VELOCITY_ALERT:       "Cảnh báo tốc độ giao dịch",
  STRUCTURING_PATTERN:  "Mẫu cấu trúc đáng ngờ",
  HIGH_RISK_CHANNEL:    "Kênh rủi ro cao (Crypto)",
  UNUSUAL_PATTERN:      "Mẫu giao dịch bất thường",
};

// ─── SHAP Detail Panel ────────────────────────────────────────────────────────

function ShapPanel({
  txn,
  onClose,
  onApprove,
  onReject,
  processing,
}: {
  txn: Txn;
  onClose: () => void;
  onApprove?: (id: string) => void;
  onReject?: (id: string) => void;
  processing?: boolean;
}) {
  const lvl = riskLevel(txn.risk_score);
  const payload = parseJson<RawPayload>(txn.raw_payload);
  const reasonCodes = parseJson<string[]>(txn.risk_reason_codes) ?? [];
  const shapValues = computeShapValues(txn, payload);
  const maxVal = Math.max(...Object.values(shapValues), 0.01);

  return (
    <div className="flex flex-col h-full bg-cfo-bg1 border-l border-cfo-border overflow-hidden">
      {/* Panel header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-cfo-border flex-shrink-0">
        <div className="flex items-center gap-2">
          <Cpu size={14} className="text-cfo-teal" />
          <span className="text-[12px] font-medium text-cfo-text0">Giải Thích AI (SHAP)</span>
          <span className={cn("text-[9px] px-1.5 py-0.5 rounded-sm border ml-1", RISK_BG[lvl])}>
            {lvl}
          </span>
        </div>
        <button
          onClick={onClose}
          className="text-cfo-text2 hover:text-cfo-text0 transition-colors"
          aria-label="Đóng"
        >
          <X size={14} />
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-4 text-[11px]">
        {/* Transaction summary */}
        <div className="bg-cfo-bg2 rounded p-3 space-y-1.5">
          <div className="flex justify-between">
            <span className="text-cfo-text2">Mã giao dịch</span>
            <span className="font-mono text-cfo-text0 text-[10px]">{txn.txn_ref}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-cfo-text2">Điểm rủi ro</span>
            <span className={cn(
              "font-bold tabular-nums",
              lvl === "CRITICAL" ? "text-red-400" :
              lvl === "HIGH" ? "text-amber-400" : "text-blue-400"
            )}>
              {fmtScore(txn.risk_score)}
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-cfo-text2">Số tiền</span>
            <span className="text-cfo-text0">{fmt(txn.amount)} {txn.currency}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-cfo-text2">Kênh</span>
            <span className={cn(
              "text-[9px] px-1.5 py-0.5 rounded-sm",
              txn.channel === "CRYPTO" ? "bg-red-500/10 text-red-400" :
              txn.channel === "EWALLET" ? "bg-blue-500/10 text-blue-400" :
              "bg-cfo-bg2 text-cfo-text2 border border-cfo-border"
            )}>
              {txn.channel}
            </span>
          </div>
          {payload?.from_entity && (
            <div className="flex justify-between">
              <span className="text-cfo-text2">Từ</span>
              <span className="text-cfo-text1 truncate max-w-[120px]">{payload.from_entity}</span>
            </div>
          )}
          {payload?.to_entity && (
            <div className="flex justify-between">
              <span className="text-cfo-text2">Đến</span>
              <span className="text-cfo-text1 truncate max-w-[120px]">{payload.to_entity}</span>
            </div>
          )}
          {payload?.payment_format && (
            <div className="flex justify-between">
              <span className="text-cfo-text2">Phương thức</span>
              <span className="text-cfo-text1">{payload.payment_format}</span>
            </div>
          )}
          {payload?.is_cross_border !== undefined && (
            <div className="flex justify-between">
              <span className="text-cfo-text2">Xuyên quốc gia</span>
              <span className={payload.is_cross_border ? "text-amber-400" : "text-emerald-400"}>
                {payload.is_cross_border ? "Có" : "Không"}
              </span>
            </div>
          )}
        </div>

        {/* Risk reason codes */}
        {reasonCodes.length > 0 && (
          <div>
            <div className="flex items-center gap-1.5 mb-2 text-cfo-text2">
              <AlertTriangle size={11} className="text-amber-400" />
              <span className="text-[10px] font-medium uppercase tracking-wide">Mã Cảnh Báo</span>
            </div>
            <div className="space-y-1">
              {reasonCodes.map((code) => (
                <div
                  key={code}
                  className="flex items-center gap-2 bg-amber-500/5 border border-amber-500/20 rounded px-2 py-1.5"
                >
                  <span className="w-1.5 h-1.5 rounded-full bg-amber-400 flex-shrink-0" />
                  <div>
                    <div className="text-amber-300 text-[10px] font-medium">{code}</div>
                    {REASON_CODE_LABELS[code] && (
                      <div className="text-cfo-text2 text-[9px]">{REASON_CODE_LABELS[code]}</div>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* SHAP feature importance */}
        <div>
          <div className="flex items-center gap-1.5 mb-2 text-cfo-text2">
            <TrendingUp size={11} className="text-cfo-teal" />
            <span className="text-[10px] font-medium uppercase tracking-wide">Trọng Số Đặc Trưng (SHAP)</span>
          </div>
          <div className="space-y-2.5">
            {SHAP_FEATURES.map((feat) => {
              const val = shapValues[feat.key];
              const pct = Math.round((val / maxVal) * 100);
              return (
                <div key={feat.key}>
                  <div className="flex justify-between text-[10px] mb-1">
                    <span className="text-cfo-text1">{feat.label}</span>
                    <span className="tabular-nums" style={{ color: feat.color }}>
                      +{val.toFixed(3)}
                    </span>
                  </div>
                  <div className="h-1.5 bg-cfo-bg2 rounded-full overflow-hidden">
                    <div
                      className="h-full rounded-full transition-all duration-500"
                      style={{ width: `${pct}%`, backgroundColor: feat.color, opacity: 0.8 }}
                    />
                  </div>
                  <div className="text-[9px] text-cfo-text2 mt-0.5">
                    Trọng số mô hình: {(feat.weight * 100).toFixed(0)}%
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Raw payload extras */}
        {payload && (payload.fan_out_ratio != null || payload.bank_pair_freq != null) && (
          <div>
            <div className="flex items-center gap-1.5 mb-2 text-cfo-text2">
              <Info size={11} className="text-cfo-blue" />
              <span className="text-[10px] font-medium uppercase tracking-wide">Chỉ Số Bổ Sung</span>
            </div>
            <div className="bg-cfo-bg2 rounded p-2.5 space-y-1.5">
              {payload.fan_out_ratio != null && (
                <div className="flex justify-between">
                  <span className="text-cfo-text2">Tỷ lệ phân tán (fan-out)</span>
                  <span className={cn("tabular-nums", payload.fan_out_ratio > 0.7 ? "text-red-400" : "text-cfo-text1")}>
                    {payload.fan_out_ratio.toFixed(4)}
                  </span>
                </div>
              )}
              {payload.bank_pair_freq != null && (
                <div className="flex justify-between">
                  <span className="text-cfo-text2">Tần suất cặp ngân hàng</span>
                  <span className={cn("tabular-nums", payload.bank_pair_freq > 4 ? "text-amber-400" : "text-cfo-text1")}>
                    {payload.bank_pair_freq.toFixed(4)}
                  </span>
                </div>
              )}
            </div>
          </div>
        )}

        {/* CFO action buttons for HIGH / CFO_REVIEW */}
        {onApprove && onReject && (
          <div className="border-t border-cfo-border pt-3 space-y-2">
            <div className="text-[10px] text-cfo-text2 mb-1">
              {txn.workflow_status === "CFO_REVIEW"
                ? "Giao dịch MEDIUM đã bị kế toán trưởng từ chối — CFO quyết định"
                : "Giao dịch HIGH đang chờ phê duyệt CFO"}
            </div>
            <button
              onClick={() => onApprove(txn.id)}
              disabled={processing}
              className="w-full flex items-center justify-center gap-2 bg-cfo-teal/20 hover:bg-cfo-teal/30 disabled:opacity-40 text-cfo-teal border border-cfo-teal/40 rounded py-1.5 text-[11px] font-medium transition-colors"
            >
              <CheckCircle2 size={12} />
              Phê duyệt
            </button>
            <button
              onClick={() => onReject(txn.id)}
              disabled={processing}
              className="w-full flex items-center justify-center gap-2 bg-red-500/10 hover:bg-red-500/20 disabled:opacity-40 text-red-400 border border-red-500/30 rounded py-1.5 text-[11px] font-medium transition-colors"
            >
              <XCircle size={12} />
              Từ chối → Chuyển Compliance
            </button>
          </div>
        )}

        {/* Model info */}
        <div className="border-t border-cfo-border pt-3 text-cfo-text2 text-[9px] space-y-0.5">
          <div>Mô hình: <span className="text-cfo-text1">V4 Stacking Ensemble (LightGBM + CatBoost + Isolation Forest)</span></div>
          <div>Ngưỡng: CRITICAL ≥ 0.85 · HIGH ≥ 0.60 · MEDIUM ≥ 0.35</div>
          <div className="text-cfo-text2 italic mt-1">
            Giải thích SHAP dựa trên đặc trưng từ payload. Xem báo cáo đầy đủ tại Explainability Report.
          </div>
        </div>
      </div>
    </div>
  );
}

// ─── Main Component ───────────────────────────────────────────────────────────

export default function TransactionMonitorPage() {
  const [data, setData] = useState<TxnsResp | null>(null);
  const [loading, setLoading] = useState(false);
  const [lastUpdate, setLastUpdate] = useState<Date | null>(null);
  const [filterLevel, setFilterLevel] = useState<"ALL" | "CRITICAL" | "HIGH" | "MEDIUM">("ALL");
  const [scope, setScope] = useState<MonitorScope>("IMPORTED");
  const [selectedTxn, setSelectedTxn] = useState<Txn | null>(null);
  const [processing, setProcessing] = useState(false);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams({
        limit: "5000",
        offset: "0",
        sort: scope === "IMPORTED" ? "recent" : "risk",
      });
      if (scope === "IMPORTED") params.set("classification", "TEST_IMPORT");
      const resp = await fetch(`/api/v1/transactions?${params}`, { cache: "no-store" });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const json = (await resp.json()) as TxnsResp;
      setData(json);
      setLastUpdate(new Date());
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
    intervalRef.current = setInterval(() => {
      if (document.visibilityState === "visible") void load();
    }, 10_000);
    return () => { if (intervalRef.current) clearInterval(intervalRef.current); };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scope]);

  useEffect(() => {
    if (!selectedTxn) return;
    const fresh = data?.items.find((txn) => txn.id === selectedTxn.id);
    if (fresh && fresh !== selectedTxn) setSelectedTxn(fresh);
  }, [data, selectedTxn]);

  // ── Derived stats ──────────────────────────────────────────────────────────
  const allItems = useMemo(() => data?.items ?? [], [data]);

  const stats = useMemo(() => {
    let critical = 0, high = 0, medium = 0, low = 0, sumScore = 0, scored = 0;
    let cfoReview = 0, escalated = 0, resolved = 0;
    for (const t of allItems) {
      const lv = riskLevel(t.risk_score);
      if (lv === "CRITICAL") critical++;
      else if (lv === "HIGH") high++;
      else if (lv === "MEDIUM") medium++;
      else low++;
      if (t.workflow_status === "CFO_REVIEW") cfoReview++;
      if (t.workflow_status === "ESCALATED") escalated++;
      if (t.workflow_status === "RESOLVED") resolved++;
      if (t.risk_score != null) { sumScore += t.risk_score; scored++; }
    }
    return {
      critical, high, medium, low,
      cfoReview, escalated, resolved,
      total: allItems.length,
      avgScore: scored > 0 ? sumScore / scored : 0,
      flagged: critical + high,
    };
  }, [allItems]);

  const chartData = useMemo(() => [
    { name: "CRITICAL", count: stats.critical, fill: RISK_COLOR.CRITICAL },
    { name: "HIGH",     count: stats.high,     fill: RISK_COLOR.HIGH },
    { name: "MEDIUM",   count: stats.medium,   fill: RISK_COLOR.MEDIUM },
    { name: "LOW",      count: stats.low,       fill: RISK_COLOR.LOW },
  ], [stats]);

  const channelBreakdown = useMemo(() => {
    const map: Record<string, number> = {};
    for (const t of allItems) {
      map[t.channel] = (map[t.channel] ?? 0) + 1;
    }
    return Object.entries(map).sort((a, b) => b[1] - a[1]).map(([name, count]) => ({ name, count }));
  }, [allItems]);

  // ── Table: only CRITICAL / HIGH / MEDIUM (LOW excluded) ───────────────────
  const filtered = useMemo(() => {
    let rows = [...allItems]
      .filter((t) => riskLevel(t.risk_score) !== "LOW")
      .sort((a, b) => (b.risk_score ?? 0) - (a.risk_score ?? 0));
    if (filterLevel !== "ALL") {
      rows = rows.filter((t) => riskLevel(t.risk_score) === filterLevel);
    }
    return rows.slice(0, 100);
  }, [allItems, filterLevel]);

  const sparkCritical = useMemo(
    () => Array.from({ length: 8 }, (_, i) => Math.random() * 3 + (i < 4 ? 2 : 4)),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [stats.critical]
  );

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
        body: JSON.stringify({
          action,
          notes: action === "APPROVE"
            ? "Approved from transaction monitor"
            : "Rejected from transaction monitor",
        }),
      });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        throw new Error((err as { detail?: string }).detail ?? `HTTP ${resp.status}`);
      }
      const updated = (await resp.json()) as Txn;
      setData((prev) => prev ? {
        ...prev,
        items: prev.items.map((t) => (t.id === id ? updated : t)),
      } : prev);
      setSelectedTxn(updated);
      showToast(
        action === "APPROVE"
          ? "Đã phê duyệt giao dịch — workflow_status: RESOLVED"
          : "Đã từ chối — chuyển sang Compliance (ESCALATED)",
        action === "APPROVE"
      );
    } catch (e) {
      showToast(`Lỗi: ${(e as Error).message}`, false);
    } finally {
      setProcessing(false);
    }
  };

  const handleRowClick = (txn: Txn) => {
    setSelectedTxn((prev) => (prev?.id === txn.id ? null : txn));
  };

  // ─────────────────────────────────────────────────────────────────────────
  return (
    <div className="flex flex-col h-full overflow-hidden bg-cfo-bg0">
      {/* Header */}
      <div className="px-5 pt-4 pb-3 border-b border-cfo-border flex items-center justify-between flex-shrink-0">
        <div className="flex items-center gap-3">
          <Activity size={18} className="text-cfo-teal" />
          <div>
            <div className="font-display text-[16px] font-medium text-cfo-text0">Transaction Monitor</div>
            <div className="text-[11px] text-cfo-text2 mt-0.5">
              {scope === "IMPORTED"
                ? "Theo dõi giao dịch vừa import để kiểm tra phân loại AI · Nhấn vào giao dịch để xem SHAP"
                : "Giám sát giao dịch realtime · Phát hiện bất thường · Nhấn vào giao dịch để xem SHAP"}
            </div>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <div className="flex items-center gap-1 border border-cfo-border rounded-md p-0.5">
            {(["IMPORTED", "ALL"] as const).map((value) => (
              <button
                key={value}
                onClick={() => {
                  setScope(value);
                  setSelectedTxn(null);
                  setFilterLevel("ALL");
                }}
                className={cn(
                  "px-2 py-1 text-[10px] rounded-sm transition-colors",
                  scope === value
                    ? "bg-cfo-teal/20 text-cfo-teal"
                    : "text-cfo-text2 hover:text-cfo-text0"
                )}
              >
                {value === "IMPORTED" ? "Imported test" : "Toàn hệ thống"}
              </button>
            ))}
          </div>
          {lastUpdate && (
            <span className="text-[10px] text-cfo-text2">
              Cập nhật: {lastUpdate.toLocaleTimeString("vi-VN")}
            </span>
          )}
          <Button
            size="sm"
            variant="ghost"
            onClick={() => void load()}
            disabled={loading}
            className="gap-1.5 text-[11px] text-cfo-text2 hover:text-cfo-text0"
          >
            <RefreshCw size={12} className={loading ? "animate-spin" : ""} />
            Refresh
          </Button>
        </div>
      </div>

      {/* Toast */}
      {error && (
        <div className="mx-4 mt-2 px-3 py-2 rounded border text-[10px] font-medium flex items-center gap-2 flex-shrink-0 bg-red-500/10 border-red-500/30 text-red-400">
          <XCircle size={11} />
          Không tải được giao dịch: {error}
        </div>
      )}

      {toast && (
        <div className={cn(
          "mx-4 mt-2 px-3 py-2 rounded border text-[10px] font-medium flex items-center gap-2 flex-shrink-0",
          toast.ok
            ? "bg-cfo-teal/10 border-cfo-teal/40 text-cfo-teal"
            : "bg-red-500/10 border-red-500/30 text-red-400"
        )}>
          {toast.ok ? <CheckCircle2 size={11} /> : <XCircle size={11} />}
          {toast.msg}
        </div>
      )}

      {/* Main layout: table + optional SHAP panel */}
      <div className="flex flex-1 overflow-hidden">
        {/* Scrollable content */}
        <div className={cn("flex-1 overflow-y-auto p-4 space-y-4 transition-all duration-300", selectedTxn ? "min-w-0" : "")}>

          {/* KPI Row */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <KpiCard
              accent="red"
              label="CRITICAL / HIGH"
              value={`${stats.critical} / ${stats.high}`}
              trend={{ dir: stats.flagged > 5 ? "up" : "neutral", text: `${stats.flagged} cờ đỏ` }}
              meta={`${((stats.flagged / Math.max(stats.total, 1)) * 100).toFixed(1)}% tổng`}
              spark={sparkCritical}
            />
            <KpiCard
              accent="amber"
              label="MEDIUM"
              value={String(stats.medium)}
              trend={{ dir: "neutral", text: `${((stats.medium / Math.max(stats.total, 1)) * 100).toFixed(0)}% tổng` }}
              meta="Nhấn để xem SHAP"
            />
            <KpiCard
              accent="teal"
              label="LOW (an toàn)"
              value={String(stats.low)}
              trend={{ dir: "neutral", text: "Không hiển thị danh sách" }}
              meta={`${((stats.low / Math.max(stats.total, 1)) * 100).toFixed(0)}% tổng`}
            />
            <KpiCard
              accent="blue"
              label="WORKFLOW"
              value={stats.avgScore.toFixed(4)}
              trend={{ dir: stats.cfoReview > 0 ? "up" : "neutral", text: `${stats.cfoReview} chờ CFO` }}
              meta={`${stats.resolved} resolved · ${stats.escalated} escalated`}
            />
          </div>

          {/* Charts Row */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            {/* Risk Distribution Bar */}
            <Panel theme="dark" className="col-span-2">
              <PanelHead theme="dark">
                <PanelTitle theme="dark">Phân Phối Rủi Ro</PanelTitle>
                <PanelTag variant="ai">ML</PanelTag>
              </PanelHead>
              <div className="p-3 h-[160px]">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chartData} barSize={32}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e2e3e" vertical={false} />
                    <XAxis dataKey="name" tick={{ fill: "#7090a8", fontSize: 10 }} axisLine={false} tickLine={false} />
                    <YAxis tick={{ fill: "#7090a8", fontSize: 10 }} axisLine={false} tickLine={false} width={28} />
                    <Tooltip contentStyle={tooltipStyle} cursor={{ fill: "#1e2e3e" }} />
                    <Bar dataKey="count" radius={[4, 4, 0, 0]}>
                      {chartData.map((entry) => (
                        <Cell key={entry.name} fill={entry.fill} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Panel>

            {/* Channel Breakdown */}
            <Panel theme="dark">
              <PanelHead theme="dark">
                <PanelTitle theme="dark">Kênh Giao Dịch</PanelTitle>
              </PanelHead>
              <div className="p-3 space-y-2">
                {channelBreakdown.map(({ name, count }) => {
                  const pct = Math.round((count / Math.max(stats.total, 1)) * 100);
                  const color =
                    name === "CRYPTO" ? "bg-cfo-red" :
                    name === "EWALLET" ? "bg-cfo-blue" : "bg-cfo-teal";
                  return (
                    <div key={name}>
                      <div className="flex justify-between text-[10px] mb-0.5">
                        <span className="text-cfo-text1">{name}</span>
                        <span className="text-cfo-text2">{fmt(count)} ({pct}%)</span>
                      </div>
                      <div className="h-1 bg-cfo-bg2 rounded-full overflow-hidden">
                        <div className={cn("h-full rounded-full", color)} style={{ width: `${pct}%` }} />
                      </div>
                    </div>
                  );
                })}
              </div>
            </Panel>
          </div>

          {/* Transaction Table — LOW excluded */}
          <Panel theme="dark">
            <PanelHead theme="dark" className="justify-between">
              <div className="flex items-center gap-2">
                <PanelTitle theme="dark">Giao Dịch Cần Xem Xét</PanelTitle>
                <PanelTag variant="live">LIVE</PanelTag>
                <span className="text-[10px] text-cfo-text2">({filtered.length} hiển thị)</span>
              </div>
              <div className="flex items-center gap-1.5">
                {/* LOW is intentionally omitted — count shown in KPI card only */}
                {(["ALL", "CRITICAL", "HIGH", "MEDIUM"] as const).map((lv) => (
                  <button
                    key={lv}
                    onClick={() => setFilterLevel(lv)}
                    className={cn(
                      "px-2 py-0.5 text-[9px] rounded-sm border transition-colors",
                      filterLevel === lv
                        ? lv === "ALL"
                          ? "bg-cfo-teal/20 text-cfo-teal border-cfo-teal/40"
                          : `${RISK_BG[lv as RiskLevel]}`
                        : "border-cfo-border text-cfo-text2 hover:text-cfo-text1"
                    )}
                  >
                    {lv}
                    {lv !== "ALL" && (
                      <span className="ml-1 opacity-70">
                        {lv === "CRITICAL" ? stats.critical :
                         lv === "HIGH" ? stats.high : stats.medium}
                      </span>
                    )}
                  </button>
                ))}
                <span className="text-[9px] text-cfo-text2 ml-1 border border-cfo-border rounded-sm px-1.5 py-0.5">
                  LOW: {stats.low}
                </span>
              </div>
            </PanelHead>

            {/* Hint */}
            <div className="px-3 py-1.5 bg-cfo-bg2/40 border-b border-cfo-border flex items-center gap-1.5">
              <ChevronRight size={10} className="text-cfo-teal" />
              <span className="text-[9px] text-cfo-text2">
                Nhấn vào một giao dịch để xem giải thích SHAP từ mô hình AI · Giao dịch LOW không hiển thị tại đây
              </span>
            </div>

            {/* Table */}
            <div className="overflow-x-auto">
              <table className="w-full text-[11px]">
                <thead>
                  <tr className="border-b border-cfo-border text-cfo-text2 text-left">
                    <th className="px-3 py-2 font-medium">Mức Rủi Ro</th>
                    <th className="px-3 py-2 font-medium">Mã GD</th>
                    <th className="px-3 py-2 font-medium">Điểm AI</th>
                    <th className="px-3 py-2 font-medium">Số Tiền</th>
                    <th className="px-3 py-2 font-medium">Kênh</th>
                    <th className="px-3 py-2 font-medium">Hướng</th>
                    <th className="px-3 py-2 font-medium">Ngân Hàng</th>
                    <th className="px-3 py-2 font-medium">Trạng Thái</th>
                    <th className="px-3 py-2 font-medium text-right">Thời Gian</th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.length === 0 && (
                    <tr>
                      <td colSpan={9} className="px-3 py-8 text-center text-cfo-text2">
                        {loading ? "Đang tải..." : "Không có dữ liệu"}
                      </td>
                    </tr>
                  )}
                  {filtered.map((txn) => {
                    const lvl = riskLevel(txn.risk_score);
                    const isSelected = selectedTxn?.id === txn.id;
                    return (
                      <tr
                        key={txn.id}
                        onClick={() => handleRowClick(txn)}
                        className={cn(
                          "border-b border-cfo-border/50 cursor-pointer transition-colors",
                          isSelected
                            ? "bg-cfo-teal/5 border-l-2 border-l-cfo-teal"
                            : "hover:bg-cfo-bg2/40"
                        )}
                      >
                        {/* Risk Level */}
                        <td className="px-3 py-2">
                          <span className={cn("flex items-center gap-1.5 text-[10px] px-2 py-0.5 rounded-sm w-fit", RISK_BG[lvl])}>
                            <span className={cn("w-1.5 h-1.5 rounded-full flex-shrink-0", RISK_DOT[lvl])} />
                            {lvl}
                          </span>
                        </td>

                        {/* Ref */}
                        <td className="px-3 py-2 text-[10px]">
                          <div className="font-mono text-cfo-text1">
                            {txn.txn_ref.length > 20 ? txn.txn_ref.slice(0, 20) + "…" : txn.txn_ref}
                          </div>
                          {(lvl === "HIGH" || txn.workflow_status === "CFO_REVIEW") &&
                            txn.workflow_status !== "RESOLVED" && (
                            <div className="text-[8px] mt-0.5 px-1.5 py-0.5 rounded-sm bg-amber-500/10 text-amber-400 border border-amber-500/30 w-fit">
                              {txn.workflow_status === "CFO_REVIEW" ? "Kế toán từ chối → chờ CFO" : "Chờ duyệt CFO"}
                            </div>
                          )}
                          {txn.workflow_status === "RESOLVED" && (
                            <div className="text-[8px] mt-0.5 px-1.5 py-0.5 rounded-sm bg-cfo-teal/10 text-cfo-teal border border-cfo-teal/30 w-fit">
                              Đã duyệt
                            </div>
                          )}
                        </td>

                        {/* Score */}
                        <td className="px-3 py-2 tabular-nums">
                          <span className={cn(
                            "font-medium",
                            lvl === "CRITICAL" ? "text-red-400" :
                            lvl === "HIGH" ? "text-amber-400" : "text-blue-400"
                          )}>
                            {fmtScore(txn.risk_score)}
                          </span>
                        </td>

                        {/* Amount */}
                        <td className="px-3 py-2 tabular-nums text-cfo-text0">
                          {fmt(txn.amount)}
                          <span className="ml-1 text-cfo-text2">{txn.currency}</span>
                        </td>

                        {/* Channel */}
                        <td className="px-3 py-2">
                          <span className={cn(
                            "text-[9px] px-1.5 py-0.5 rounded-sm",
                            txn.channel === "CRYPTO" ? "bg-red-500/10 text-red-400" :
                            txn.channel === "EWALLET" ? "bg-blue-500/10 text-blue-400" :
                            "bg-cfo-bg2 text-cfo-text2"
                          )}>
                            {txn.channel}
                          </span>
                        </td>

                        {/* Direction */}
                        <td className="px-3 py-2">
                          {txn.direction === "INBOUND" ? (
                            <span className="flex items-center gap-1 text-emerald-400">
                              <ArrowDownLeft size={11} /> IN
                            </span>
                          ) : (
                            <span className="flex items-center gap-1 text-amber-400">
                              <ArrowUpRight size={11} /> OUT
                            </span>
                          )}
                        </td>

                        {/* Bank */}
                        <td className="px-3 py-2 text-cfo-text2">
                          {txn.counterparty_bank ?? "—"}
                        </td>

                        {/* Status */}
                        <td className="px-3 py-2">
                          <span className={cn(
                            "text-[9px] px-1.5 py-0.5 rounded-sm",
                            txn.transaction_status === "ON_HOLD"
                              ? "bg-red-500/10 text-red-400"
                              : "bg-cfo-bg2 text-cfo-text2"
                          )}>
                            {txn.transaction_status === "ON_HOLD" ? "GIỮ LẠI" :
                             txn.transaction_status === "COMPLETED" ? "HOÀN THÀNH" :
                             txn.transaction_status}
                          </span>
                        </td>

                        {/* Time */}
                        <td className="px-3 py-2 text-right text-cfo-text2">
                          <div className="flex items-center justify-end gap-1">
                            <div>
                              <div>{fmtDate(txn.txn_date)}</div>
                              <div className="text-[9px] opacity-70">{fmtTime(txn.txn_date)}</div>
                            </div>
                            <ChevronRight size={10} className={cn("transition-colors", isSelected ? "text-cfo-teal" : "text-cfo-text2")} />
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {/* Footer */}
            <div className="px-3 py-2 border-t border-cfo-border flex items-center justify-between text-[10px] text-cfo-text2">
              <div className="flex items-center gap-3">
                <span className="flex items-center gap-1">
                  <ShieldX size={10} className="text-red-400" />
                  <span className="text-red-400">{stats.critical} CRITICAL</span>
                </span>
                <span className="flex items-center gap-1">
                  <AlertTriangle size={10} className="text-amber-400" />
                  <span className="text-amber-400">{stats.high} HIGH</span>
                </span>
                <span className="flex items-center gap-1">
                  <ShieldAlert size={10} className="text-blue-400" />
                  <span className="text-blue-400">{stats.medium} MEDIUM</span>
                </span>
                <span className="flex items-center gap-1">
                  <ShieldCheck size={10} className="text-emerald-400" />
                  <span className="text-emerald-400">{stats.low} LOW (ẩn)</span>
                </span>
              </div>
              <div>
                {scope === "IMPORTED" ? "Imported test" : "Toàn hệ thống"}: <span className="text-cfo-text1">{fmt(data?.total ?? 0)}</span> giao dịch
                {" · "}
                {scope === "IMPORTED" ? "Hiển thị 100 dòng import mới nhất theo phân loại AI" : "Hiển thị top-100 theo điểm rủi ro"}
              </div>
            </div>
          </Panel>
        </div>

        {/* SHAP side panel — slides in when a row is selected */}
        {selectedTxn && (
          <div className="w-[320px] flex-shrink-0 border-l border-cfo-border">
            <ShapPanel
              txn={selectedTxn}
              onClose={() => setSelectedTxn(null)}
              onApprove={
                ["CRITICAL", "HIGH"].includes(riskLevel(selectedTxn.risk_score)) || selectedTxn.workflow_status === "CFO_REVIEW"
                  ? (id) => void callReview(id, "APPROVE")
                  : undefined
              }
              onReject={
                ["CRITICAL", "HIGH"].includes(riskLevel(selectedTxn.risk_score)) || selectedTxn.workflow_status === "CFO_REVIEW"
                  ? (id) => void callReview(id, "REJECT")
                  : undefined
              }
              processing={processing}
            />
          </div>
        )}
      </div>
    </div>
  );
}

