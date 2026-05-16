"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ResponsiveContainer, Treemap } from "recharts";

import api from "../../lib/api-client";
import { formatVND } from "../../lib/formatters";
import { RiskBadge } from "./AlertFeed";

interface HeatmapItem {
  name: string;
  value: number;
  riskScore: number;
}

interface RiskTxn {
  txn_ref: string;
  amount: number;
  score: number;
  time: string;
}

const fallbackData: HeatmapItem[] = [
  { name: "Merchant A", value: 12_500_000_000, riskScore: 0.22 },
  { name: "Merchant B", value: 8_100_000_000, riskScore: 0.51 },
  { name: "Merchant C", value: 6_700_000_000, riskScore: 0.74 },
  { name: "Merchant D", value: 3_200_000_000, riskScore: 0.91 },
  { name: "Merchant E", value: 2_400_000_000, riskScore: 0.37 },
];

export default function RiskHeatmap() {
  const [data, setData] = useState<HeatmapItem[]>(fallbackData);
  const [selected, setSelected] = useState<HeatmapItem | null>(null);

  useEffect(() => {
    async function load() {
      try {
        const response = await api.get<HeatmapItem[]>("/api/v1/reports/risk-heatmap", {
          params: { period: "24h" },
        });
        setData(response.data);
      } catch {
        setData(fallbackData);
      }
    }
    load();
  }, []);

  return (
    <section className="exec-panel heatmap-panel">
      <div className="exec-panel-header">
        <h2>Risk heatmap</h2>
        <span>Merchant volume and risk</span>
      </div>
      <ResponsiveContainer width="100%" height={340}>
        <Treemap
          data={data}
          dataKey="value"
          nameKey="name"
          content={<RiskTreemapCell onSelect={setSelected} />}
          isAnimationActive={false}
        />
      </ResponsiveContainer>
      {selected && <MerchantSheet merchant={selected} onClose={() => setSelected(null)} />}
    </section>
  );
}

function RiskTreemapCell(props: any) {
  const { x, y, width, height, name, riskScore, value, onSelect } = props;
  if (width <= 0 || height <= 0) return null;
  return (
    <g onClick={() => onSelect({ name, riskScore, value })} style={{ cursor: "pointer" }}>
      <rect x={x} y={y} width={width} height={height} fill={getRiskColor(Number(riskScore))} stroke="#ffffff" />
      {width > 90 && height > 48 && (
        <>
          <text x={x + 10} y={y + 20} fill="#18202a" fontSize={13} fontWeight={600}>
            {name}
          </text>
          <text x={x + 10} y={y + 40} fill="#657286" fontSize={12}>
            {(Number(value) / 1e9).toFixed(1)}T
          </text>
        </>
      )}
    </g>
  );
}

function MerchantSheet({ merchant, onClose }: { merchant: HeatmapItem; onClose: () => void }) {
  const txns: RiskTxn[] = Array.from({ length: 5 }, (_, index) => ({
    txn_ref: `${merchant.name.replace(/\s/g, "").toUpperCase()}-${index + 1}`,
    amount: merchant.value / (index + 6),
    score: Math.max(0, merchant.riskScore - index * 0.04),
    time: `${String(9 + index).padStart(2, "0")}:00`,
  }));

  return (
    <aside className="sheet">
      <div className="sheet-header">
        <div>
          <h3>{merchant.name}</h3>
          <RiskBadge level={riskLevel(merchant.riskScore)} />
        </div>
        <button onClick={onClose}>Dong</button>
      </div>
      <table className="risk-table">
        <thead>
          <tr>
            <th>Txn</th>
            <th>Amount</th>
            <th>Score</th>
            <th>Time</th>
          </tr>
        </thead>
        <tbody>
          {txns.map((txn) => (
            <tr key={txn.txn_ref}>
              <td>{txn.txn_ref}</td>
              <td>{formatVND(txn.amount)}</td>
              <td>{(txn.score * 100).toFixed(0)}%</td>
              <td>{txn.time}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <Link className="detail-link" href={`/executive/risk?merchant=${encodeURIComponent(merchant.name)}`}>
        Xem chi tiet
      </Link>
    </aside>
  );
}

function getRiskColor(score: number) {
  if (score < 0.85) return "#E1F5EE";
  if (score < 0.95) return "#FAEEDA";
  if (score < 0.99) return "#FCEBEB";
  return "#F09595";
}

function riskLevel(score: number) {
  if (score < 0.85) return "LOW";
  if (score < 0.95) return "MEDIUM";
  if (score < 0.99) return "HIGH";
  return "CRITICAL";
}
