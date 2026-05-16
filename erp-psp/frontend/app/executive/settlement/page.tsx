"use client";

import { useEffect, useMemo, useState } from "react";
import type React from "react";
import { CheckCircle2, Clock3, RefreshCw, Wallet } from "lucide-react";

type Summary = {
  total: number;
  risk: Record<string, number>;
  workflow: Record<string, number>;
  avg_score: number;
  channels: Array<{ name: string; count: number }>;
};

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
  ledger_status: string;
  workflow_status: string;
  risk_score?: number | null;
};

type ListResponse = { total: number; items: Txn[] };

function fmtNumber(value: number | null | undefined) {
  return new Intl.NumberFormat("vi-VN").format(Number(value ?? 0));
}

function fmtMoney(txn: Txn) {
  return `${fmtNumber(txn.amount)} ${txn.currency}`;
}

function fmtDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("vi-VN");
}

export default function SettlementPage() {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [transactions, setTransactions] = useState<Txn[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [summaryResponse, listResponse] = await Promise.all([
        fetch("/api/v1/transactions/summary", { cache: "no-store" }),
        fetch("/api/v1/transactions?limit=120&sort=recent", { cache: "no-store" }),
      ]);
      if (!summaryResponse.ok) throw new Error(`Summary HTTP ${summaryResponse.status}`);
      if (!listResponse.ok) throw new Error(`Transactions HTTP ${listResponse.status}`);
      setSummary((await summaryResponse.json()) as Summary);
      setTransactions(((await listResponse.json()) as ListResponse).items ?? []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không tải được dữ liệu settlement");
      setSummary(null);
      setTransactions([]);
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

  const outbound = useMemo(() => transactions.filter((txn) => txn.direction === "OUTBOUND"), [transactions]);
  const pendingSettlement = useMemo(
    () => outbound.filter((txn) => !["COMPLETED", "RESOLVED"].includes(txn.transaction_status) && txn.workflow_status !== "RESOLVED"),
    [outbound],
  );
  const completed = useMemo(
    () => transactions.filter((txn) => txn.transaction_status === "COMPLETED" || txn.workflow_status === "RESOLVED"),
    [transactions],
  );

  return (
    <>
      <div className="px-5 pt-4 pb-3 border-b border-cfo-border flex items-center gap-3 flex-shrink-0">
        <Wallet size={18} className="text-cfo-teal" />
        <div>
          <div className="font-display text-[16px] font-medium text-cfo-text0">Settlement</div>
          <div className="text-[11px] text-cfo-text2 mt-0.5">Theo dõi thanh toán/settlement từ transaction ledger; chưa có API settlement batch riêng</div>
        </div>
        <button className="ml-auto rounded border border-cfo-border px-3 py-2 text-[11px] text-cfo-text0 hover:bg-cfo-bg2 disabled:opacity-50" onClick={() => void load()} disabled={loading}>
          <RefreshCw size={13} className={loading ? "inline animate-spin" : "inline"} /> Refresh
        </button>
      </div>

      <div className="px-5 py-4 flex-1 overflow-auto grid gap-3.5">
        {error ? <div className="rounded border border-cfo-red/40 bg-cfo-red-dim px-3 py-2 text-[12px] text-cfo-red">Lỗi kết nối: {error}</div> : null}

        <div className="grid grid-cols-4 gap-3">
          <Metric icon={<Wallet size={15} />} label="Total transactions" value={fmtNumber(summary?.total)} tone="text-cfo-blue" />
          <Metric icon={<Clock3 size={15} />} label="Pending settlement" value={fmtNumber(pendingSettlement.length)} tone="text-cfo-amber" />
          <Metric icon={<CheckCircle2 size={15} />} label="Resolved/completed" value={fmtNumber(completed.length)} tone="text-cfo-green" />
          <Metric label="CFO review" value={fmtNumber(summary?.workflow?.CFO_REVIEW)} tone="text-cfo-red" />
        </div>

        <section className="rounded border border-cfo-border bg-cfo-bg1 overflow-hidden">
          <div className="px-4 py-3 border-b border-cfo-border">
            <div className="font-display text-[13px] font-medium text-cfo-text0">Outbound settlement queue</div>
            <div className="mt-1 text-[11px] text-cfo-text2">Tạm dùng giao dịch OUTBOUND từ /api/v1/transactions để giám sát settlement.</div>
          </div>
          <div className="max-h-[calc(100vh-325px)] overflow-auto">
            <table className="w-full text-[11px]">
              <thead className="sticky top-0 bg-cfo-bg0 z-[1]">
                <tr>
                  <th className="tbl-head text-cfo-text2">Txn ref</th>
                  <th className="tbl-head text-cfo-text2">Time</th>
                  <th className="tbl-head text-cfo-text2">Amount</th>
                  <th className="tbl-head text-cfo-text2">Channel</th>
                  <th className="tbl-head text-cfo-text2">Bank</th>
                  <th className="tbl-head text-cfo-text2">Txn status</th>
                  <th className="tbl-head text-cfo-text2">Workflow</th>
                </tr>
              </thead>
              <tbody>
                {outbound.length === 0 ? (
                  <tr><td colSpan={7} className="py-10 text-center text-cfo-text2">Không có outbound transaction để theo dõi settlement</td></tr>
                ) : outbound.map((txn) => (
                  <tr key={txn.id} className="border-t border-cfo-border hover:bg-cfo-bg2">
                    <td className="tbl-cell text-cfo-text0 font-medium">{txn.txn_ref}</td>
                    <td className="tbl-cell text-cfo-text2">{fmtDate(txn.txn_date)}</td>
                    <td className="tbl-cell text-cfo-text1 tabular-nums">{fmtMoney(txn)}</td>
                    <td className="tbl-cell text-cfo-text1">{txn.channel}</td>
                    <td className="tbl-cell text-cfo-text1">{txn.counterparty_bank ?? "—"}</td>
                    <td className="tbl-cell text-cfo-text1">{txn.transaction_status}</td>
                    <td className="tbl-cell text-cfo-blue">{txn.workflow_status}</td>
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
