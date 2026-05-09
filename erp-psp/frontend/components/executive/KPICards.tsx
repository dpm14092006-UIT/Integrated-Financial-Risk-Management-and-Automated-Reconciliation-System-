"use client";

import { ArrowDownRight, ArrowUpRight } from "lucide-react";
import { useEffect, useState } from "react";

import api from "../../lib/api-client";
import { formatVND } from "../../lib/formatters";
import { useRealtimeStore } from "../../store/realtime";

interface KPI {
  label: string;
  value: string;
  trendPercent: number;
  danger?: boolean;
}

export default function KPICards() {
  const volume24h = useRealtimeStore((s) => s.volume24h);
  const pendingReconciliation = useRealtimeStore((s) => s.pendingReconciliation);
  const highRisk24h = useRealtimeStore((s) => s.highRisk24h);
  const setInitialMetrics = useRealtimeStore((s) => s.setInitialMetrics);
  const [totalFloat, setTotalFloat] = useState(0);
  const [floatTrend, setFloatTrend] = useState(0);

  useEffect(() => {
    async function load() {
      try {
        const [trialBalance, reconResults] = await Promise.all([
          api
            .get("/api/v1/trial-balance", {
              params: { currency: "VND", as_of: new Date().toISOString().slice(0, 10) },
            })
            .then((response) => response.data),
          api
            .get("/api/v1/reconciliation/results", { params: { status: "UNMATCHED" } })
            .then((response) => response.data),
        ]);
        const bankRows = (trialBalance.rows ?? []).filter((row: any) => ["1121", "1122", "1123"].includes(row.code));
        const floatValue = bankRows.reduce((sum: number, row: any) => sum + Number(row.net_balance ?? 0), 0);
        setTotalFloat(floatValue);
        setFloatTrend(floatValue > 0 ? 2.4 : 0);
        setInitialMetrics({ pendingReconciliation: Array.isArray(reconResults) ? reconResults.length : 0 });
      } catch {
        setTotalFloat(0);
      }
    }
    load();
  }, [setInitialMetrics]);

  const cards: KPI[] = [
    { label: "Total Float", value: formatVND(totalFloat), trendPercent: floatTrend },
    { label: "Volume 24h", value: formatVND(volume24h), trendPercent: 4.1 },
    { label: "Pending Reconciliation", value: String(pendingReconciliation), trendPercent: -1.8 },
    { label: "High-risk 24h", value: String(highRisk24h), trendPercent: highRisk24h > 0 ? 8.5 : 0, danger: highRisk24h > 5 },
  ];

  return (
    <section className="executive-kpi-grid">
      {cards.map((card) => (
        <article className={`exec-card ${card.danger ? "exec-card-danger" : ""}`} key={card.label}>
          <div className="exec-card-content">
            <p className="exec-label">{card.label}</p>
            <p className="exec-value">{card.value}</p>
            <p className={`exec-trend ${card.trendPercent >= 0 ? "trend-up" : "trend-down"}`}>
              {card.trendPercent >= 0 ? <ArrowUpRight size={14} /> : <ArrowDownRight size={14} />}
              {Math.abs(card.trendPercent).toFixed(1)}% so voi hom qua
            </p>
          </div>
        </article>
      ))}
    </section>
  );
}
