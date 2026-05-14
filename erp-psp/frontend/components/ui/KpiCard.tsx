"use client";

import { memo } from "react";
import { Line, LineChart, ResponsiveContainer } from "recharts";
import { cn } from "../../lib/cn";

type Accent = "blue" | "teal" | "amber" | "red";

const accentMap: Record<Accent, { bar: string; stroke: string; value: string }> = {
  blue: { bar: "bg-cfo-blue", stroke: "#1e90ff", value: "text-cfo-text0" },
  teal: { bar: "bg-cfo-teal", stroke: "#00d4a8", value: "text-cfo-text0" },
  amber: { bar: "bg-cfo-amber", stroke: "#f5a623", value: "text-cfo-amber" },
  red: { bar: "bg-cfo-red", stroke: "#ff4a4a", value: "text-cfo-red" },
};

interface KpiCardProps {
  accent: Accent;
  label: string;
  value: string;
  trend?: { dir: "up" | "down" | "neutral"; text: string };
  meta?: string;
  spark?: number[];
}

export const KpiCard = memo(function KpiCard({ accent, label, value, trend, meta, spark = [] }: KpiCardProps) {
  const { bar, stroke, value: valueColor } = accentMap[accent];
  const data = spark.map((y, i) => ({ x: i, y }));
  const trendCls =
    trend?.dir === "up"
      ? "text-cfo-green"
      : trend?.dir === "down"
        ? "text-cfo-red"
        : "text-cfo-text2";

  return (
    <div className="kpi-finance relative bg-cfo-bg1 border border-cfo-border rounded p-3.5 overflow-hidden">
      <span className={cn("absolute top-0 left-0 right-0 h-0.5", bar)} />
      <div className="text-[10px] tracking-wide text-cfo-text2 mb-1.5">{label}</div>
      <div className={cn("text-[20px] font-medium leading-none tabular-nums", valueColor)}>
        {value}
      </div>
      <div className="flex items-center gap-1 mt-1.5 text-[10px]">
        {trend && <span className={trendCls}>{trend.text}</span>}
        {meta && <span className="text-cfo-text2">{meta}</span>}
      </div>
      {data.length > 0 && (
        <div className="absolute bottom-2 right-2 w-[60px] h-6 opacity-50">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data}>
              <Line type="monotone" dataKey="y" stroke={stroke} strokeWidth={1.5} dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
});
