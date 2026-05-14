"use client";

import { useEffect, useMemo, useState } from "react";
import type React from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Activity, Gauge, RefreshCw, ShieldCheck, SlidersHorizontal } from "lucide-react";

import { Panel, PanelHead, PanelTag, PanelTitle } from "../../../components/ui/Panel";
import { Button } from "../../../components/ui/Button";

type ScoreBucket = { bucket: string; count: number };
type TierRow = { model: string; auc: string; precision: string; recall: string };
type MlOverviewResponse = {
  engine?: {
    running?: boolean;
    model_loaded?: boolean;
    model_version?: string;
    raw?: {
      manifest?: Record<string, unknown>;
      threshold_config?: {
        single_threshold?: number;
        cost_optimal_threshold?: number;
        multi_tier?: Record<string, { score_min?: number; precision?: number; recall_contribution?: number; daily_alert_estimate?: number }>;
      } | null;
      monitoring_config?: {
        score_baseline?: Record<string, number>;
        alert_volume_baseline?: Record<string, { daily_estimate?: number }>;
        tier_thresholds?: Record<string, number>;
      } | null;
    };
  };
  report?: {
    model_version?: string;
    performance_metrics?: {
      test_set?: { auc_roc?: number; precision?: number; recall?: number; best_threshold?: number };
      per_model_val_auc?: Record<string, number | string>;
      classification_report?: { fraud?: { precision?: number; recall?: number } };
    };
    charts_data?: {
      score_distribution?: ScoreBucket[];
      sub_model_val_auc?: { model: string; auc: number }[];
    };
  };
};

const FALLBACK_SCORE_DIST: ScoreBucket[] = [
  { bucket: "0.0-0.1", count: 0 },
  { bucket: "0.1-0.2", count: 0 },
  { bucket: "0.2-0.3", count: 0 },
  { bucket: "0.3-0.4", count: 0 },
  { bucket: "0.4-0.5", count: 0 },
  { bucket: "0.5-0.6", count: 0 },
  { bucket: "0.6-0.7", count: 0 },
  { bucket: "0.7-0.8", count: 0 },
  { bucket: "0.8-0.9", count: 0 },
  { bucket: "0.9-1.0", count: 0 },
];

const LATENCY = Array.from({ length: 12 }, (_, i) => ({
  t: `${i * 5}m`,
  p50: 8 + (i % 3) * 2,
  p95: 42 + (i % 4) * 5,
  p99: 86 + (i % 5) * 7,
}));

function fixMojibakeText(value: string): string {
  try {
    return decodeURIComponent(escape(value));
  } catch {
    return value;
  }
}

function normalizeDeep<T>(value: T): T {
  if (typeof value === "string") return fixMojibakeText(value) as T;
  if (Array.isArray(value)) return value.map((item) => normalizeDeep(item)) as T;
  if (value && typeof value === "object") {
    return Object.fromEntries(
      Object.entries(value as Record<string, unknown>).map(([key, inner]) => [fixMojibakeText(key), normalizeDeep(inner)]),
    ) as T;
  }
  return value;
}

function fmt(value: unknown, digits = 4, fallback = "N/A"): string {
  const number = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(number)) return fallback;
  return number.toFixed(digits);
}

export default function ExecutiveRisk() {
  const [data, setData] = useState<MlOverviewResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await fetch("/api/v1/ml/overview", { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      setData(normalizeDeep((await response.json()) as MlOverviewResponse));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không tải được dữ liệu model");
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

  const report = data?.report;
  const engine = data?.engine;
  const runtime = engine?.raw;
  const metrics = report?.performance_metrics;
  const testSet = metrics?.test_set;
  const thresholdConfig = runtime?.threshold_config;
  const monitoringConfig = runtime?.monitoring_config;

  const scoreDist = report?.charts_data?.score_distribution?.length ? report.charts_data.score_distribution : FALLBACK_SCORE_DIST;
  const criticalThreshold = thresholdConfig?.multi_tier?.CRITICAL?.score_min ?? monitoringConfig?.tier_thresholds?.CRITICAL ?? 0.99;
  const highAlertEstimate =
    monitoringConfig?.alert_volume_baseline?.CRITICAL?.daily_estimate ??
    thresholdConfig?.multi_tier?.CRITICAL?.daily_alert_estimate ??
    0;

  const tiers = useMemo<TierRow[]>(() => {
    const perModel = metrics?.per_model_val_auc ?? {};
    const fraud = metrics?.classification_report?.fraud;
    const subModels = report?.charts_data?.sub_model_val_auc ?? [];
    const baseRows = subModels.map((item) => ({
      model: item.model,
      auc: fmt(item.auc),
      precision: item.model.includes("Meta") ? fmt(testSet?.precision ?? fraud?.precision, 2) : "N/A",
      recall: item.model.includes("Meta") ? fmt(testSet?.recall ?? fraud?.recall, 2) : "N/A",
    }));
    const anomalyAuc = perModel.isolation_forest;
    if (anomalyAuc != null) {
      baseRows.splice(3, 0, {
        model: "IsolationForest",
        auc: typeof anomalyAuc === "number" ? fmt(anomalyAuc) : String(anomalyAuc),
        precision: "N/A",
        recall: "N/A",
      });
    }
    return baseRows.length ? baseRows : [{ model: "Meta (Stacking)", auc: fmt(testSet?.auc_roc), precision: fmt(testSet?.precision, 2), recall: fmt(testSet?.recall, 2) }];
  }, [metrics, report, testSet]);

  return (
    <>
      <div className="px-5 pt-4 pb-3 border-b border-cfo-border flex items-center gap-3">
        <div>
          <div className="font-display text-[16px] font-medium text-cfo-text0">AI Model Monitoring</div>
          <div className="text-[11px] text-cfo-text2 mt-0.5">
            Runtime {engine?.model_loaded ? "loaded" : "not loaded"} · {engine?.model_version ?? report?.model_version ?? "unknown"} · 5-layer stacking ensemble
          </div>
        </div>
        <Button theme="dark" variant="secondary" className="ml-auto" onClick={() => void load()} disabled={loading}>
          <RefreshCw size={12} className={loading ? "animate-spin" : ""} /> Reload model result
        </Button>
      </div>

      <div className="p-5 grid gap-3">
        {error ? <div className="rounded border border-cfo-red/40 bg-cfo-red-dim px-3 py-2 text-[12px] text-cfo-red">Không tải được kết quả model mới nhất: {error}</div> : null}

        <div className="grid grid-cols-4 gap-3">
          <Metric icon={<ShieldCheck size={15} />} label="Final AUC" value={fmt(testSet?.auc_roc)} tone="blue" />
          <Metric icon={<Gauge size={15} />} label="Best threshold" value={fmt(testSet?.best_threshold)} tone="green" />
          <Metric icon={<Activity size={15} />} label="Critical alerts/day" value={String(highAlertEstimate)} tone="amber" />
          <Metric icon={<SlidersHorizontal size={15} />} label="Critical threshold" value={fmt(criticalThreshold, 2)} tone="red" />
        </div>

        <div className="grid grid-cols-2 gap-3">
          <Panel theme="dark">
            <PanelHead theme="dark"><PanelTitle theme="dark">Score distribution</PanelTitle><PanelTag variant="ai">V4-20M</PanelTag></PanelHead>
            <div className="h-[260px] p-3">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={scoreDist}>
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
            <PanelHead theme="dark"><PanelTitle theme="dark">Latency P50/P95/P99</PanelTitle><PanelTag variant="live">Runtime SLA</PanelTag></PanelHead>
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
          <PanelHead theme="dark"><PanelTitle theme="dark">Per-model tier accuracy</PanelTitle><PanelTag variant="ai">ibm-v4.0</PanelTag></PanelHead>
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
              {tiers.map((tier) => (
                <tr key={tier.model} className="border-t border-cfo-border hover:bg-cfo-bg2">
                  <td className="tbl-cell text-cfo-text0">{tier.model}</td>
                  <td className="tbl-cell text-cfo-blue tabular-nums">{tier.auc}</td>
                  <td className="tbl-cell text-cfo-text1 tabular-nums">{tier.precision}</td>
                  <td className="tbl-cell text-cfo-text1 tabular-nums">{tier.recall}</td>
                  <td className={engine?.model_loaded ? "tbl-cell text-cfo-green" : "tbl-cell text-cfo-amber"}>{engine?.model_loaded ? "serving" : "report only"}</td>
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
