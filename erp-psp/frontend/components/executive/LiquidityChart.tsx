"use client";

import { useEffect } from "react";
import { Area, AreaChart, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import api from "../../lib/api-client";
import { formatVND } from "../../lib/formatters";
import { LiquidityPoint, useRealtimeStore } from "../../store/realtime";

const fallbackData = Array.from({ length: 24 }, (_, index) => {
  const hour = `${String(index).padStart(2, "0")}:00`;
  const cashIn = 1_200_000_000 + index * 35_000_000;
  const cashOut = 900_000_000 + index * 22_000_000;
  return { hour, cashIn, cashOut, netPosition: cashIn - cashOut };
});

export default function LiquidityChart() {
  const data = useRealtimeStore((s) => s.liquidity);
  const setLiquidity = useRealtimeStore((s) => s.setLiquidity);
  const lastJournalEvent = useRealtimeStore((s) => s.lastJournalEvent);

  useEffect(() => {
    async function load() {
      try {
        const response = await api.get<LiquidityPoint[]>("/api/v1/reports/liquidity", {
          params: { period: "24h" },
        });
        setLiquidity(response.data);
      } catch {
        setLiquidity(fallbackData);
      }
    }
    load();
  }, [setLiquidity]);

  useEffect(() => {
    if (!lastJournalEvent) return;
  }, [lastJournalEvent]);

  return (
    <section className="exec-panel liquidity-panel">
      <div className="exec-panel-header">
        <h2>Liquidity 24h</h2>
        <span>Realtime journal stream</span>
      </div>
      <ResponsiveContainer width="100%" height={300}>
        <AreaChart data={data.length ? data : fallbackData}>
          <XAxis dataKey="hour" />
          <YAxis tickFormatter={(v) => `${(Number(v) / 1e9).toFixed(1)}T`} />
          <Tooltip formatter={(v) => formatVND(Number(v))} />
          <Legend />
          <Area type="monotone" dataKey="cashIn" stroke="#0F6E56" fill="#E1F5EE" />
          <Area type="monotone" dataKey="cashOut" stroke="#A32D2D" fill="#FCEBEB" />
          <Line type="monotone" dataKey="netPosition" stroke="#185FA5" strokeWidth={2} />
        </AreaChart>
      </ResponsiveContainer>
    </section>
  );
}
