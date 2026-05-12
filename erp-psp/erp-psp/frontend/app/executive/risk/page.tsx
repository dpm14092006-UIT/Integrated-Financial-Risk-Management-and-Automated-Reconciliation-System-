"use client";

import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Activity, Gauge, ShieldCheck, SlidersHorizontal } from "lucide-react";

import { Panel, PanelHead, PanelTag, PanelTitle } from "../../../components/ui/Panel";
import { Button } from "../../../components/ui/Button";

const SCORE_DIST = [
  { bucket: "0.0", count: 420 }, { bucket: "0.1", count: 360 }, { bucket: "0.2", count: 240 },
  { bucket: "0.3", count: 180 }, { bucket: "0.4", count: 96 }, { bucket: "0.5", count: 72 },
  { bucket: "0.6", count: 44 }, { bucket: "0.7", count: 31 }, { bucket: "0.8", count: 18 }, { bucket: "0.9", count: 9 },
];
const LATENCY = Array.from({ length: 12 }, (_, i) => ({ t: `${i * 5}m`, p50: 58 + i % 3 * 4, p95: 122 + i % 4 * 8, p99: 164 + i % 5 * 6 }));
const TIERS = [
  { model: "IsolationForest + ECOD", auc: "0.812", precision: "0.61", recall: "0.74" },
  { model: "LightGBM", auc: "0.931", precision: "0.82", recall: "0.79" },
  { model: "CatBoost", auc: "0.927", precision: "0.80", recall: "0.81" },
  { model: "Meta Logistic", auc: "0.946", precision: "0.86", recall: "0.83" },
];

export default function ExecutiveRisk() {
  return (
    <>
      <div className="px-5 pt-4 pb-3 border-b border-cfo-border flex items-center gap-3">
        <div>
          <div className="font-display text-[16px] font-medium text-cfo-text0">AI Model Monitoring</div>
          <div className="text-[11px] text-cfo-text2 mt-0.5">Hybrid ensemble · IsolationForest + ECOD → LightGBM + CatBoost → Logistic meta</div>
        </div>
        <Button theme="dark" variant="secondary" className="ml-auto"><SlidersHorizontal size={12} /> Threshold config</Button>
      </div>

      <div className="p-5 grid gap-3">
        <div className="grid grid-cols-4 gap-3">
          <Metric icon={<ShieldCheck size={15} />} label="Final AUC" value="0.946" tone="blue" />
          <Metric icon={<Gauge size={15} />} label="P95 latency" value="146ms" tone="green" />
          <Metric icon={<Activity size={15} />} label="Alerts 24h" value="17" tone="amber" />
          <Metric icon={<SlidersHorizontal size={15} />} label="Critical threshold" value="0.85" tone="red" />
        </div>

        <div className="grid grid-cols-2 gap-3">
          <Panel theme="dark">
            <PanelHead theme="dark"><PanelTitle theme="dark">Score distribution</PanelTitle><PanelTag variant="ai">LIVE</PanelTag></PanelHead>
            <div className="h-[260px] p-3">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={SCORE_DIST}>
                  <CartesianGrid stroke="#1e304844" />
                  <XAxis dataKey="bucket" tick={{ fill: "#4a6880", fontSize: 10 }} />
                  <YAxis tick={{ fill: "#4a6880", fontSize: 10 }} />
                  <Tooltip contentStyle={{ background: "#0d1520", border: "1px solid #1e3048", color: "#e8f0f8" }} />
                  <Bar dataKey="count" fill="#1e90ff" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Panel>

          <Panel theme="dark">
            <PanelHead theme="dark"><PanelTitle theme="dark">Latency P50/P95/P99</PanelTitle><PanelTag variant="live">SLA &lt;200ms</PanelTag></PanelHead>
            <div className="h-[260px] p-3">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={LATENCY}>
                  <CartesianGrid stroke="#1e304844" />
                  <XAxis dataKey="t" tick={{ fill: "#4a6880", fontSize: 10 }} />
                  <YAxis tick={{ fill: "#4a6880", fontSize: 10 }} />
                  <Tooltip contentStyle={{ background: "#0d1520", border: "1px solid #1e3048", color: "#e8f0f8" }} />
                  <Line dataKey="p50" stroke="#39d98a" dot={false} />
                  <Line dataKey="p95" stroke="#f5a623" dot={false} />
                  <Line dataKey="p99" stroke="#ff4a4a" dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </Panel>
        </div>

        <Panel theme="dark">
          <PanelHead theme="dark"><PanelTitle theme="dark">Per-model tier accuracy</PanelTitle><PanelTag variant="ai">HYBRID</PanelTag></PanelHead>
          <table className="w-full text-[11px]">
            <thead>
              <tr className="bg-cfo-bg0">
                <th className="tbl-head text-cfo-text2">Tier</th>
                <th className="tbl-head text-cfo-text2">AUC</th>
                <th className="tbl-head text-cfo-text2">Precision</th>
                <th className="tbl-head text-cfo-text2">Recall</th>
                <th className="tbl-head text-cfo-text2">Status</th>
              </tr>
            </thead>
            <tbody>
              {TIERS.map((tier) => (
                <tr key={tier.model} className="border-t border-cfo-border hover:bg-cfo-bg2">
                  <td className="tbl-cell text-cfo-text0">{tier.model}</td>
                  <td className="tbl-cell text-cfo-blue tabular-nums">{tier.auc}</td>
                  <td className="tbl-cell text-cfo-text1 tabular-nums">{tier.precision}</td>
                  <td className="tbl-cell text-cfo-text1 tabular-nums">{tier.recall}</td>
                  <td className="tbl-cell text-cfo-green">healthy</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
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
