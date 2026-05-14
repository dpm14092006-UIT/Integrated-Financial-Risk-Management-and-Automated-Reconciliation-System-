"use client";

import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Area,
  AreaChart,
  CartesianGrid,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AlertTriangle, ArrowLeftRight, RefreshCw } from "lucide-react";

import { Panel, PanelHead, PanelTag, PanelTitle } from "../../../components/ui/Panel";
import { KpiCard } from "../../../components/ui/KpiCard";
import { Chip } from "../../../components/ui/Chip";
import { Button } from "../../../components/ui/Button";
import { reconciliationService } from "../../../lib/services";
import { useRealtimeStore } from "../../../store/realtime";
import { formatVND } from "../../../lib/formatters";
import { cn } from "../../../lib/cn";

export default function CFOOverviewPage() {
  const [today, setToday] = useState("");
  useEffect(() => { setToday(new Date().toLocaleDateString("vi-VN")); }, []);
  const { data: results = [] } = useQuery({
    queryKey: ["reconciliation", "ALL"],
    queryFn: () => reconciliationService.listResults({}),
    refetchInterval: 60_000,
  });

  const counts = useMemo(() => {
    const buckets = { MATCHED: 0, PARTIAL: 0, UNMATCHED: 0 };
    for (const r of results) {
      if (r.match_type === "MATCHED") buckets.MATCHED++;
      else if (r.match_type === "PARTIAL") buckets.PARTIAL++;
      else if (r.match_type === "UNMATCHED") buckets.UNMATCHED++;
    }
    return buckets;
  }, [results]);

  const partialList = useMemo(
    () => results.filter((r) => r.match_type === "PARTIAL" || r.match_type === "UNMATCHED").slice(0, 5),
    [results]
  );

  const liquidityFromStore = useRealtimeStore((s) => s.liquidity);
  const liquidityData = useMemo(() => {
    if (liquidityFromStore.length > 0) {
      return liquidityFromStore.map((p) => ({
        hour: p.hour,
        cashIn: p.cashIn / 1_000_000_000,
        cashOut: p.cashOut / 1_000_000_000,
        net: p.netPosition / 1_000_000_000,
      }));
    }
    const now = new Date();
    return Array.from({ length: 24 }, (_, i) => {
      const h = (now.getHours() - 23 + i + 24) % 24;
      const ci = 40 + Math.random() * 60;
      const co = 30 + Math.random() * 50;
      return { hour: `${String(h).padStart(2, "0")}:00`, cashIn: ci, cashOut: co, net: ci - co };
    });
  }, [liquidityFromStore]);

  const alerts = useRealtimeStore((s) => s.alerts);
  const fallbackAlerts: AlertRowData[] = [
    { id: "a1", refLabel: "TXN-9f2a1c · VCB", desc: "Smurfing: 10 txns <500K/45min", pct: 94, level: "critical", time: "2m ago" },
    { id: "a2", refLabel: "TXN-3b8e2d · CTB", desc: "Circular: A→B→C→A / 38h", pct: 78, level: "high", time: "14m ago" },
    { id: "a3", refLabel: "TXN-7a0f4e · BNB", desc: "Fan-out ratio 0.91 · USDT", pct: 71, level: "high", time: "31m ago" },
    { id: "a4", refLabel: "TXN-2c5d9b · VCB", desc: "Z-score +3.4σ · round number", pct: 52, level: "med", time: "1h ago" },
  ];
  const alertsToRender: AlertRowData[] = alerts.length
    ? alerts.slice(0, 6).map((a) => ({
        id: a.event_id ?? a.transaction_id,
        refLabel: `${a.transaction_id.slice(0, 10)} · ${a.currency}`,
        desc: a.explanation_text ?? "Risk pattern detected",
        pct: Math.round(a.risk_score * 100),
        level:
          a.risk_level === "CRITICAL" ? "critical" : a.risk_level === "HIGH" ? "high" : "med",
        time: a.timestamp ? new Date(a.timestamp).toLocaleTimeString("vi-VN") : "now",
      }))
    : fallbackAlerts;

  return (
    <>
      <div className="px-5 pt-4 pb-3 border-b border-cfo-border flex items-center gap-3 flex-shrink-0">
        <div>
          <div className="font-display text-[16px] font-medium text-cfo-text0">CFO Overview</div>
          <div className="text-[11px] text-cfo-text2 mt-0.5">
            {today} · Dữ liệu cập nhật realtime qua SSE
          </div>
        </div>
        <div className="ml-auto flex gap-2">
          <Button theme="dark" variant="secondary">Export PDF</Button>
          <Button theme="dark" variant="primary">Tạo STR report</Button>
        </div>
      </div>

      <div className="px-5 py-4 flex-1 flex flex-col gap-3.5">
        <div className="grid grid-cols-4 gap-2.5">
          <KpiCard
            accent="blue"
            label="TOTAL FLOAT"
            value="₫847.3T"
            trend={{ dir: "up", text: "▲ 3.2%" }}
            meta="vs hôm qua"
            spark={[20, 16, 18, 10, 12, 6, 8]}
          />
          <KpiCard
            accent="teal"
            label="VOLUME 24H"
            value="₫2.14T"
            trend={{ dir: "up", text: "▲ 11.7%" }}
            meta="1,847 txns"
            spark={[18, 14, 16, 8, 10, 4, 6]}
          />
          <KpiCard
            accent="amber"
            label="PENDING RECON"
            value={String(counts.UNMATCHED + counts.PARTIAL)}
            trend={{ dir: "down", text: `▲ ${counts.UNMATCHED}` }}
            meta="cần xử lý"
            spark={[8, 10, 6, 12, 14, 16, 18]}
          />
          <KpiCard
            accent="red"
            label="HIGH-RISK (24H)"
            value={String(alertsToRender.filter((a) => a.level !== "med").length)}
            trend={{
              dir: "down",
              text: `${alertsToRender.filter((a) => a.level === "critical").length} CRITICAL`,
            }}
            meta={`· ${alertsToRender.filter((a) => a.level === "high").length} HIGH`}
            spark={[20, 20, 20, 18, 20, 10, 8]}
          />
        </div>

        <div className="grid grid-cols-[1fr_340px] gap-2.5">
          <Panel theme="dark" className="flex flex-col">
            <PanelHead theme="dark">
              <PanelTitle theme="dark">Liquidity — Cash Flow 24h</PanelTitle>
              <PanelTag variant="live">LIVE</PanelTag>
              <div className="ml-auto flex gap-1.5">
                <Button theme="dark" variant="ghost" size="sm">1D</Button>
                <Button theme="dark" variant="secondary" size="sm">7D</Button>
              </div>
            </PanelHead>
            <div className="px-3.5 py-2.5 flex-1">
              <div className="h-[180px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={liquidityData} margin={{ top: 5, right: 8, left: -10, bottom: 0 }}>
                    <defs>
                      <linearGradient id="gradIn" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor="#00d4a8" stopOpacity={0.3} />
                        <stop offset="100%" stopColor="#00d4a8" stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid stroke="#1e304844" strokeDasharray="0" />
                    <XAxis
                      dataKey="hour"
                      tick={{ fill: "#4a6880", fontSize: 9 }}
                      axisLine={false}
                      tickLine={false}
                      interval={3}
                    />
                    <YAxis
                      tick={{ fill: "#4a6880", fontSize: 9 }}
                      axisLine={false}
                      tickLine={false}
                      tickFormatter={(v: number) => `${v.toFixed(0)}B`}
                    />
                    <Tooltip
                      contentStyle={{
                        background: "#0d1520",
                        border: "1px solid #1e3048",
                        fontSize: 10,
                        color: "#e8f0f8",
                      }}
                    />
                    <Area
                      type="monotone"
                      dataKey="cashIn"
                      stroke="#00d4a8"
                      strokeWidth={1.5}
                      fill="url(#gradIn)"
                      dot={false}
                    />
                    <Line type="monotone" dataKey="cashOut" stroke="#ff4a4a" strokeWidth={1.5} dot={false} />
                    <Line
                      type="monotone"
                      dataKey="net"
                      stroke="#1e90ff"
                      strokeWidth={2}
                      strokeDasharray="4 3"
                      dot={false}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </div>
          </Panel>

          <Panel theme="dark" className="flex flex-col">
            <PanelHead theme="dark">
              <PanelTitle theme="dark">Risk alerts</PanelTitle>
              <PanelTag variant="ai">AI SENTINEL</PanelTag>
            </PanelHead>
            <div className="flex-1 overflow-y-auto max-h-[200px]">
              {alertsToRender.map((a) => (
                <AlertRowCard key={a.id} {...a} />
              ))}
            </div>
          </Panel>
        </div>

        <div className="grid grid-cols-2 gap-2.5">
          <Panel theme="dark">
            <PanelHead theme="dark">
              <PanelTitle theme="dark">XAI Explanation — TXN-9f2a1c</PanelTitle>
              <PanelTag variant="ai">SHAP · Hybrid XAI</PanelTag>
              <div className="ml-auto">
                <Button theme="dark" variant="danger" size="sm">Gen STR</Button>
              </div>
            </PanelHead>
            <div className="p-3.5">
              <div className="flex items-center gap-2 mb-2.5">
                <div className="text-[22px] font-medium text-cfo-red">94.1%</div>
                <div className="text-[10px] text-cfo-text2 leading-tight">
                  risk score
                  <br />
                  <span className="text-cfo-red">CRITICAL</span>
                </div>
                <div className="ml-auto text-[9px] text-cfo-text2 text-right leading-tight">
                  LightGBM: 89% · CatBoost: 91%
                  <br />
                  Meta v1.0 · 96ms
                </div>
              </div>
              <div className="flex flex-col gap-1.5">
                <XaiBar feature="velocity_1h" value={0.34} pct={34} dir="neg" />
                <XaiBar feature="txn_count_24h" value={0.28} pct={28} dir="neg" />
                <XaiBar feature="is_round_number" value={0.19} pct={19} dir="neg" />
                <XaiBar feature="z_score_amount" value={0.12} pct={12} dir="neg" />
                <XaiBar feature="currency_mismatch" value={0.07} pct={7} dir="pos" />
              </div>
              <div className="mt-2.5 p-2 bg-cfo-bg0 rounded-sm border border-cfo-border text-[10px] text-cfo-text2 leading-relaxed">
                - Tần suất bất thường: 10 giao dịch / 45 phút (velocity_1h=10)
                <br />
                - Số tiền tròn bất thường: dấu hiệu Smurfing (is_round_number)
                <br />
                - Lệch 3.4σ so với lịch sử tài khoản
              </div>
            </div>
          </Panel>

          <Panel theme="dark" className="flex flex-col">
            <div className="flex border-b border-cfo-border">
              <button className="px-3.5 py-2 text-[10px] text-cfo-blue border-b-2 border-cfo-blue -mb-px tracking-wide">
                Reconciliation
              </button>
              <button className="px-3.5 py-2 text-[10px] text-cfo-text2 border-b-2 border-transparent -mb-px tracking-wide">
                Risk heatmap
              </button>
              <button className="px-3.5 py-2 text-[10px] text-cfo-text2 border-b-2 border-transparent -mb-px tracking-wide">
                STR queue
              </button>
            </div>
            <div className="grid grid-cols-3 gap-1.5 px-3.5 py-2 border-b border-cfo-border text-center">
              <MiniKpi value={counts.MATCHED} label="Matched" color="text-cfo-green" />
              <MiniKpi value={counts.PARTIAL} label="Partial" color="text-cfo-amber" />
              <MiniKpi value={counts.UNMATCHED} label="Unmatched" color="text-cfo-red" />
            </div>
            <div className="flex-1 overflow-y-auto max-h-[200px]">
              <table className="w-full border-collapse text-[10px]">
                <thead>
                  <tr>
                    <th className="tbl-head text-cfo-text2 bg-cfo-bg1">REF</th>
                    <th className="tbl-head text-cfo-text2 bg-cfo-bg1">AMOUNT</th>
                    <th className="tbl-head text-cfo-text2 bg-cfo-bg1">BANK</th>
                    <th className="tbl-head text-cfo-text2 bg-cfo-bg1">STATUS</th>
                    <th className="tbl-head text-cfo-text2 bg-cfo-bg1">DIFF</th>
                  </tr>
                </thead>
                <tbody>
                  {partialList.length === 0 && (
                    <tr>
                      <td colSpan={5} className="tbl-cell text-center text-cfo-text2 py-3">
                        Chưa có dữ liệu
                      </td>
                    </tr>
                  )}
                  {partialList.map((r) => (
                    <tr key={r.id} className="border-b border-cfo-border last:border-b-0 hover:bg-cfo-bg2">
                      <td className="tbl-cell text-cfo-text0 font-medium">
                        {r.txn_ref ?? r.transaction_id?.slice(0, 10) ?? r.id.slice(0, 10)}
                      </td>
                      <td className="tbl-cell text-cfo-text1 tabular-nums">
                        {r.amount != null ? formatVND(r.amount) : "—"}
                      </td>
                      <td className="tbl-cell text-cfo-text1">{r.bank ?? "—"}</td>
                      <td className="tbl-cell">
                        <Chip
                          theme="dark"
                          variant={
                            r.match_type === "MATCHED"
                              ? "matched"
                              : r.match_type === "PARTIAL"
                                ? "partial"
                                : "unmatched"
                          }
                        >
                          {r.match_type}
                        </Chip>
                      </td>
                      <td
                        className={cn(
                          "tbl-cell tabular-nums",
                          r.match_type === "MATCHED"
                            ? "text-cfo-green"
                            : r.match_type === "PARTIAL"
                              ? "text-cfo-amber"
                              : "text-cfo-red"
                        )}
                      >
                        {r.difference_amount ? formatVND(r.difference_amount) : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        </div>
      </div>
    </>
  );
}

interface AlertRowData {
  id: string;
  refLabel: string;
  desc: string;
  pct: number;
  level: "critical" | "high" | "med";
  time: string;
}

function AlertRowCard({ refLabel, desc, pct, level, time }: AlertRowData) {
  const iconMap = {
    critical: { Icon: AlertTriangle, cls: "bg-cfo-red-dim text-cfo-red" },
    high: { Icon: ArrowLeftRight, cls: "bg-cfo-amber-dim text-cfo-amber" },
    med: { Icon: RefreshCw, cls: "bg-cfo-blue-dim text-cfo-blue" },
  };
  const { Icon, cls } = iconMap[level];
  const pctColor =
    level === "critical" ? "text-cfo-red" : level === "high" ? "text-cfo-amber" : "text-cfo-blue";

  return (
    <div className="flex items-start gap-2.5 px-3.5 py-2.5 border-b border-cfo-border last:border-b-0 hover:bg-cfo-bg2 cursor-pointer">
      <div className={cn("w-6 h-6 rounded-sm flex items-center justify-center flex-shrink-0 mt-0.5", cls)}>
        <Icon size={11} />
      </div>
      <div className="flex-1 min-w-0">
        <div className="text-[10px] text-cfo-text0 font-medium">{refLabel}</div>
        <div className="text-[10px] text-cfo-text2 mt-0.5 truncate">{desc}</div>
      </div>
      <div className="flex-shrink-0 text-right">
        <div className={cn("text-[13px] font-medium", pctColor)}>{pct}%</div>
        <div className="text-[9px] text-cfo-text2 mt-0.5">{time}</div>
      </div>
    </div>
  );
}

function MiniKpi({ value, label, color }: { value: number | string; label: string; color: string }) {
  return (
    <div className="text-center">
      <div className={cn("text-[16px] font-medium tabular-nums", color)}>{value}</div>
      <div className="text-[9px] text-cfo-text2 mt-0.5">{label}</div>
    </div>
  );
}

function XaiBar({
  feature,
  value,
  pct,
  dir,
}: {
  feature: string;
  value: number;
  pct: number;
  dir: "neg" | "pos";
}) {
  const fillCls = dir === "neg" ? "bg-cfo-red-dim text-cfo-red" : "bg-cfo-blue-dim text-cfo-blue";
  const pctColor = dir === "neg" ? "text-cfo-text2" : "text-cfo-blue";
  return (
    <div className="flex items-center gap-2">
      <div className="text-[10px] text-cfo-text1 w-[120px] flex-shrink-0 truncate">{feature}</div>
      <div className="flex-1 h-3.5 bg-cfo-bg0 rounded-sm overflow-hidden">
        <div
          className={cn(
            "h-full rounded-sm flex items-center justify-end px-1.5 text-[9px] font-medium transition-all",
            fillCls
          )}
          style={{ width: `${Math.min(100, pct * 2.5)}%` }}
        >
          {value.toFixed(2)}
        </div>
      </div>
      <div className={cn("text-[10px] w-8 text-right flex-shrink-0 tabular-nums", pctColor)}>{pct}%</div>
    </div>
  );
}
