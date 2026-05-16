"use client";

import { useEffect, useMemo, useState } from "react";
import type React from "react";
import { Briefcase, FileWarning, RefreshCw, ShieldAlert } from "lucide-react";

type Txn = {
  id: string;
  txn_ref: string;
  txn_date: string;
  amount: number;
  currency: string;
  channel: string;
  direction: string;
  counterparty_bank?: string | null;
  merchant_code?: string | null;
  transaction_status: string;
  risk_status: string;
  workflow_status: string;
  compliance_status: string;
  risk_score?: number | null;
  risk_reason_codes?: string | null;
};

type ListResponse = { total: number; items: Txn[] };
type ReviewedResponse = { total: number; items: Txn[] };

function fmtNumber(value: number | null | undefined) {
  return new Intl.NumberFormat("vi-VN").format(Number(value ?? 0));
}

function fmtScore(value: number | null | undefined) {
  return value == null ? "N/A" : value.toFixed(4);
}

function fmtDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("vi-VN");
}

function level(score: number | null | undefined) {
  if (score == null) return "UNSCORED";
  if (score >= 0.99) return "CRITICAL";
  if (score >= 0.95) return "HIGH";
  if (score >= 0.85) return "MEDIUM";
  return "LOW";
}

function levelTone(riskLevel: string) {
  if (riskLevel === "CRITICAL") return "text-cfo-red bg-cfo-red-dim border-cfo-red/40";
  if (riskLevel === "HIGH") return "text-cfo-amber bg-cfo-amber-dim border-cfo-amber/40";
  if (riskLevel === "MEDIUM") return "text-cfo-blue bg-cfo-blue-dim border-cfo-blue/40";
  return "text-cfo-text2 bg-cfo-bg2 border-cfo-border";
}

export default function CaseManagementPage() {
  const [high, setHigh] = useState<Txn[]>([]);
  const [critical, setCritical] = useState<Txn[]>([]);
  const [rejected, setRejected] = useState<Txn[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [criticalResponse, highResponse, rejectResponse] = await Promise.all([
        fetch("/api/v1/transactions?limit=150&risk_level=CRITICAL", { cache: "no-store" }),
        fetch("/api/v1/transactions?limit=150&risk_level=HIGH", { cache: "no-store" }),
        fetch("/api/v1/transactions/reviewed?action=REJECT&limit=150", { cache: "no-store" }),
      ]);
      if (!criticalResponse.ok) throw new Error(`Critical HTTP ${criticalResponse.status}`);
      if (!highResponse.ok) throw new Error(`High HTTP ${highResponse.status}`);
      if (!rejectResponse.ok) throw new Error(`Rejected HTTP ${rejectResponse.status}`);
      setCritical(((await criticalResponse.json()) as ListResponse).items ?? []);
      setHigh(((await highResponse.json()) as ListResponse).items ?? []);
      setRejected(((await rejectResponse.json()) as ReviewedResponse).items ?? []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không tải được case management");
      setCritical([]);
      setHigh([]);
      setRejected([]);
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

  const cases = useMemo(() => {
    const byId = new Map<string, Txn>();
    [...critical, ...high, ...rejected].forEach((txn) => byId.set(txn.id, txn));
    return Array.from(byId.values()).sort((a, b) => (b.risk_score ?? 0) - (a.risk_score ?? 0)).slice(0, 120);
  }, [critical, high, rejected]);

  const openCases = useMemo(
    () => cases.filter((txn) => !["RESOLVED"].includes(txn.workflow_status) || txn.compliance_status === "FLAGGED"),
    [cases],
  );

  return (
    <>
      <div className="px-5 pt-4 pb-3 border-b border-cfo-border flex items-center gap-3 flex-shrink-0">
        <Briefcase size={18} className="text-cfo-amber" />
        <div>
          <div className="font-display text-[16px] font-medium text-cfo-text0">Case Management</div>
          <div className="text-[11px] text-cfo-text2 mt-0.5">Theo dõi case AML/risk từ HIGH/CRITICAL và giao dịch bị từ chối</div>
        </div>
        <button className="ml-auto rounded border border-cfo-border px-3 py-2 text-[11px] text-cfo-text0 hover:bg-cfo-bg2 disabled:opacity-50" onClick={() => void load()} disabled={loading}>
          <RefreshCw size={13} className={loading ? "inline animate-spin" : "inline"} /> Refresh
        </button>
      </div>

      <div className="px-5 py-4 flex-1 overflow-auto grid gap-3.5">
        {error ? <div className="rounded border border-cfo-red/40 bg-cfo-red-dim px-3 py-2 text-[12px] text-cfo-red">Lỗi kết nối: {error}</div> : null}

        <div className="grid grid-cols-4 gap-3">
          <Metric icon={<ShieldAlert size={15} />} label="Critical" value={fmtNumber(critical.length)} tone="text-cfo-red" />
          <Metric icon={<ShieldAlert size={15} />} label="High" value={fmtNumber(high.length)} tone="text-cfo-amber" />
          <Metric icon={<FileWarning size={15} />} label="Rejected / compliance" value={fmtNumber(rejected.length)} tone="text-cfo-red" />
          <Metric icon={<Briefcase size={15} />} label="Open cases" value={fmtNumber(openCases.length)} tone="text-cfo-blue" />
        </div>

        <section className="rounded border border-cfo-border bg-cfo-bg1 overflow-hidden">
          <div className="px-4 py-3 border-b border-cfo-border">
            <div className="font-display text-[13px] font-medium text-cfo-text0">Danh sách case cần theo dõi</div>
            <div className="mt-1 text-[11px] text-cfo-text2">Nguồn hiện tại: transaction risk workflow + reviewed rejected. Chưa có bảng case AML độc lập.</div>
          </div>
          <div className="max-h-[calc(100vh-325px)] overflow-auto">
            <table className="w-full text-[11px]">
              <thead className="sticky top-0 bg-cfo-bg0 z-[1]">
                <tr>
                  <th className="tbl-head text-cfo-text2">Risk</th>
                  <th className="tbl-head text-cfo-text2">Txn ref</th>
                  <th className="tbl-head text-cfo-text2">Score</th>
                  <th className="tbl-head text-cfo-text2">Amount</th>
                  <th className="tbl-head text-cfo-text2">Channel</th>
                  <th className="tbl-head text-cfo-text2">Workflow</th>
                  <th className="tbl-head text-cfo-text2">Compliance</th>
                  <th className="tbl-head text-cfo-text2">Time</th>
                </tr>
              </thead>
              <tbody>
                {cases.length === 0 ? (
                  <tr><td colSpan={8} className="py-10 text-center text-cfo-text2">Chưa có case AML/risk từ dữ liệu hiện tại</td></tr>
                ) : cases.map((txn) => {
                  const riskLevel = level(txn.risk_score);
                  return (
                    <tr key={txn.id} className="border-t border-cfo-border hover:bg-cfo-bg2">
                      <td className="tbl-cell"><span className={`rounded border px-2 py-1 text-[10px] ${levelTone(riskLevel)}`}>{riskLevel}</span></td>
                      <td className="tbl-cell text-cfo-text0 font-medium">{txn.txn_ref}<div className="text-cfo-text2">{txn.risk_reason_codes ?? "—"}</div></td>
                      <td className="tbl-cell text-cfo-blue tabular-nums">{fmtScore(txn.risk_score)}</td>
                      <td className="tbl-cell text-cfo-text1 tabular-nums">{fmtNumber(txn.amount)} {txn.currency}</td>
                      <td className="tbl-cell text-cfo-text1">{txn.channel}</td>
                      <td className="tbl-cell text-cfo-amber">{txn.workflow_status}</td>
                      <td className="tbl-cell text-cfo-red">{txn.compliance_status}</td>
                      <td className="tbl-cell text-cfo-text2">{fmtDate(txn.txn_date)}</td>
                    </tr>
                  );
                })}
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
