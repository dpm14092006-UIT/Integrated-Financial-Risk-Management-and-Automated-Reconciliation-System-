"use client";

import { useEffect, useMemo, useState } from "react";
import type React from "react";
import { Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { AlertTriangle, Ban, CheckCircle2, Database, RefreshCw, ScanSearch, ShieldAlert } from "lucide-react";

import { Button } from "../../../components/ui/Button";
import { Panel, PanelHead, PanelTag, PanelTitle } from "../../../components/ui/Panel";

type Summary = {
  total: number;
  blocked: number;
  critical: number;
  review: number;
  proceed: number;
  unscored: number;
  avg_score: number;
  max_score: number;
  active_blacklist: number;
};

type RecentRow = {
  txn_ref: string;
  txn_date: string;
  amount: number;
  currency: string;
  channel: string;
  direction: string;
  counterparty_bank?: string;
  merchant_code?: string;
  transaction_status: string;
  risk_status: string;
  risk_score?: number | null;
  pre_screen_result: "BLOCK" | "REVIEW" | "PROCEED";
};

type ChannelRow = { channel: string; total: number; flagged: number };
type BlacklistRow = { entry_type: string; value: string; list_name: string; reason: string; severity: string };
type Overview = { summary: Summary; recent: RecentRow[]; by_channel: ChannelRow[]; blacklist: BlacklistRow[] };
type MlOverview = { engine?: { running?: boolean; model_loaded?: boolean; model_version?: string } };

const resultColors: Record<string, string> = {
  BLOCK: "#ff4a4a",
  REVIEW: "#f5a623",
  PROCEED: "#39d98a",
  UNSCORED: "#4a6880",
};
const tooltipStyle = { background: "#0d1520", border: "1px solid #33465f", color: "#ffffff" };
const tooltipTextStyle = { color: "#ffffff" };
const axisTickStyle = { fill: "#ffffff", fontSize: 10 };

function fmtNumber(value: number | undefined | null): string {
  return new Intl.NumberFormat("vi-VN").format(Number(value ?? 0));
}

function fmtMoney(value: number | undefined | null, currency: string): string {
  return `${fmtNumber(value)} ${currency}`;
}

function fmtScore(value: number | undefined | null): string {
  return value == null ? "N/A" : value.toFixed(4);
}

export default function PreScreeningPage() {
  const [data, setData] = useState<Overview | null>(null);
  const [ml, setMl] = useState<MlOverview | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [overviewResponse, mlResponse] = await Promise.all([
        fetch("/api/v1/pre-screening/overview", { cache: "no-store" }),
        fetch("/api/v1/ml/overview", { cache: "no-store" }),
      ]);
      if (!overviewResponse.ok) throw new Error(`Pre-screening HTTP ${overviewResponse.status}`);
      setData((await overviewResponse.json()) as Overview);
      setMl(mlResponse.ok ? ((await mlResponse.json()) as MlOverview) : null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không tải được dữ liệu pre-screening");
      setData(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") void load();
    }, 10000);
    return () => window.clearInterval(timer);
  }, []);

  const summary = data?.summary;
  const resultData = useMemo(
    () => [
      { name: "BLOCK", value: summary?.blocked ?? 0 },
      { name: "REVIEW", value: summary?.review ?? 0 },
      { name: "PROCEED", value: summary?.proceed ?? 0 },
      { name: "UNSCORED", value: summary?.unscored ?? 0 },
    ],
    [summary],
  );

  return (
    <>
      <div className="px-5 pt-4 pb-3 border-b border-cfo-border flex items-center gap-3 flex-shrink-0">
        <div>
          <div className="font-display text-[16px] font-medium text-cfo-text0">Pre-Screening</div>
          <div className="text-[11px] text-cfo-text2 mt-0.5">
            Sàng lọc giao dịch trước khi xử lý · {ml?.engine?.model_loaded ? `AI ${ml.engine.model_version} connected` : "AI connection pending"}
          </div>
        </div>
        <Button theme="dark" variant="secondary" className="ml-auto" onClick={() => void load()} disabled={loading}>
          <RefreshCw size={12} className={loading ? "animate-spin" : ""} /> Tải lại kết quả
        </Button>
      </div>

      <div className="px-5 py-4 flex-1 overflow-auto grid gap-3.5">
        {error ? <div className="rounded border border-cfo-red/40 bg-cfo-red-dim px-3 py-2 text-[12px] text-cfo-red">Lỗi kết nối: {error}</div> : null}

        <div className="grid grid-cols-5 gap-3">
          <Metric icon={<Database size={15} />} label="Transactions checked" value={fmtNumber(summary?.total)} tone="blue" />
          <Metric icon={<Ban size={15} />} label="Blocked" value={fmtNumber(summary?.blocked)} tone="red" />
          <Metric icon={<ShieldAlert size={15} />} label="Critical score" value={fmtNumber(summary?.critical)} tone="amber" />
          <Metric icon={<AlertTriangle size={15} />} label="Need review" value={fmtNumber(summary?.review)} tone="amber" />
          <Metric icon={<CheckCircle2 size={15} />} label="Proceed" value={fmtNumber(summary?.proceed)} tone="green" />
        </div>

        <div className="grid grid-cols-[0.85fr_1.15fr] gap-3">
          <Panel theme="dark">
            <PanelHead theme="dark"><PanelTitle theme="dark">Screening result mix</PanelTitle><PanelTag variant="live">LIVE</PanelTag></PanelHead>
            <div className="h-[280px] p-3">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie data={resultData} dataKey="value" nameKey="name" innerRadius={72} outerRadius={108} paddingAngle={2}>
                    {resultData.map((entry) => <Cell key={entry.name} fill={resultColors[entry.name]} />)}
                  </Pie>
                  <Tooltip contentStyle={tooltipStyle} labelStyle={tooltipTextStyle} itemStyle={tooltipTextStyle} />
                </PieChart>
              </ResponsiveContainer>
            </div>
          </Panel>

          <Panel theme="dark">
            <PanelHead theme="dark"><PanelTitle theme="dark">Flagged by channel</PanelTitle><PanelTag variant="ai">DB</PanelTag></PanelHead>
            <div className="h-[280px] p-3">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data?.by_channel ?? []}>
                  <CartesianGrid stroke="#1e304844" />
                  <XAxis dataKey="channel" tick={axisTickStyle} />
                  <YAxis tick={axisTickStyle} />
                  <Tooltip contentStyle={tooltipStyle} labelStyle={tooltipTextStyle} itemStyle={tooltipTextStyle} />
                  <Bar dataKey="total" fill="#1e90ff" />
                  <Bar dataKey="flagged" fill="#f5a623" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Panel>
        </div>

        <Panel theme="dark">
          <PanelHead theme="dark">
            <PanelTitle theme="dark">Latest screening results</PanelTitle>
            <PanelTag variant="ai">{fmtNumber(summary?.active_blacklist)} active blacklist</PanelTag>
          </PanelHead>
          <table className="w-full text-[11px]">
            <thead>
              <tr className="bg-cfo-bg0">
                <th className="tbl-head text-cfo-text2">Txn ref</th>
                <th className="tbl-head text-cfo-text2">Date</th>
                <th className="tbl-head text-cfo-text2">Amount</th>
                <th className="tbl-head text-cfo-text2">Channel</th>
                <th className="tbl-head text-cfo-text2">Bank</th>
                <th className="tbl-head text-cfo-text2">Risk score</th>
                <th className="tbl-head text-cfo-text2">Result</th>
                <th className="tbl-head text-cfo-text2">Status</th>
              </tr>
            </thead>
            <tbody>
              {(data?.recent ?? []).map((row) => (
                <tr key={row.txn_ref} className="border-t border-cfo-border hover:bg-cfo-bg2">
                  <td className="tbl-cell text-cfo-text0">{row.txn_ref}</td>
                  <td className="tbl-cell text-cfo-text1">{new Date(row.txn_date).toLocaleString("vi-VN")}</td>
                  <td className="tbl-cell text-cfo-text1 tabular-nums">{fmtMoney(row.amount, row.currency)}</td>
                  <td className="tbl-cell text-cfo-text1">{row.channel}</td>
                  <td className="tbl-cell text-cfo-text1">{row.counterparty_bank ?? "N/A"}</td>
                  <td className="tbl-cell text-cfo-blue tabular-nums">{fmtScore(row.risk_score)}</td>
                  <td className="tbl-cell">
                    <span className="rounded px-2 py-1 text-[10px]" style={{ color: resultColors[row.pre_screen_result], background: `${resultColors[row.pre_screen_result]}22` }}>
                      {row.pre_screen_result}
                    </span>
                  </td>
                  <td className="tbl-cell text-cfo-text1">{row.risk_status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>

        <Panel theme="dark">
          <PanelHead theme="dark"><PanelTitle theme="dark">Active watchlist / blacklist</PanelTitle><PanelTag variant="ai">PRE-SCREEN</PanelTag></PanelHead>
          <div className="grid grid-cols-2 gap-2 p-3">
            {(data?.blacklist ?? []).map((item) => (
              <div key={`${item.list_name}-${item.value}`} className="rounded border border-cfo-border bg-cfo-bg1 px-3 py-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[12px] text-cfo-text0">{item.value}</span>
                  <span className="text-[10px] text-cfo-red">{item.severity}</span>
                </div>
                <div className="mt-1 text-[11px] text-cfo-text2">{item.entry_type} · {item.list_name} · {item.reason}</div>
              </div>
            ))}
          </div>
        </Panel>

        {!data && !error ? (
          <div className="text-center py-16">
            <ScanSearch size={48} className="text-cfo-text2 mx-auto mb-4 opacity-40" />
            <div className="text-[12px] text-cfo-text2">Đang tải kết quả pre-screening...</div>
          </div>
        ) : null}
      </div>
    </>
  );
}

function Metric({ icon, label, value, tone }: { icon: React.ReactNode; label: string; value: string; tone: "blue" | "amber" | "green" | "red" }) {
  const toneMap = {
    blue: "bg-cfo-blue-dim border-cfo-blue text-cfo-blue",
    amber: "bg-cfo-amber-dim border-cfo-amber text-cfo-amber",
    green: "bg-cfo-green-dim border-cfo-green text-cfo-green",
    red: "bg-cfo-red-dim border-cfo-red text-cfo-red",
  };
  return (
    <div className={`border rounded px-3.5 py-3 ${toneMap[tone]}`}>
      <div className="flex items-center gap-2 text-[10px] opacity-90">{icon}{label}</div>
      <div className="text-[22px] font-medium tabular-nums mt-1">{value}</div>
    </div>
  );
}
