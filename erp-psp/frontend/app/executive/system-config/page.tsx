"use client";

import { useEffect, useMemo, useState } from "react";
import type React from "react";
import { Activity, Brain, Database, RefreshCw, Settings } from "lucide-react";

type MlOverview = {
  engine?: {
    running?: boolean;
    status?: string;
    model_loaded?: boolean;
    model_version?: string | null;
    url?: string;
    raw?: {
      threshold_config?: {
        multi_tier?: Record<string, { score_min?: number }>;
      };
      monitoring_config?: {
        tier_thresholds?: Record<string, number>;
      };
    };
    error?: string;
  };
};

type Summary = {
  total: number;
  risk: Record<string, number>;
  workflow: Record<string, number>;
  avg_score: number;
};

type ApiStatus = { status: string; version: string };

export default function SystemConfigPage() {
  const [ml, setMl] = useState<MlOverview | null>(null);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [api, setApi] = useState<ApiStatus | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [apiResponse, mlResponse, summaryResponse] = await Promise.all([
        fetch("/api/v1/status", { cache: "no-store" }),
        fetch("/api/v1/ml/overview", { cache: "no-store" }),
        fetch("/api/v1/transactions/summary", { cache: "no-store" }),
      ]);
      if (!apiResponse.ok) throw new Error(`Status HTTP ${apiResponse.status}`);
      if (!mlResponse.ok) throw new Error(`ML HTTP ${mlResponse.status}`);
      if (!summaryResponse.ok) throw new Error(`Transactions HTTP ${summaryResponse.status}`);
      setApi((await apiResponse.json()) as ApiStatus);
      setMl((await mlResponse.json()) as MlOverview);
      setSummary((await summaryResponse.json()) as Summary);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không tải được cấu hình hệ thống");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const thresholds = useMemo(() => {
    const runtime = ml?.engine?.raw;
    return {
      medium: runtime?.threshold_config?.multi_tier?.MEDIUM?.score_min ?? runtime?.monitoring_config?.tier_thresholds?.MEDIUM ?? 0.85,
      high: runtime?.threshold_config?.multi_tier?.HIGH?.score_min ?? runtime?.monitoring_config?.tier_thresholds?.HIGH ?? 0.95,
      critical: runtime?.threshold_config?.multi_tier?.CRITICAL?.score_min ?? runtime?.monitoring_config?.tier_thresholds?.CRITICAL ?? 0.99,
    };
  }, [ml]);

  return (
    <>
      <div className="px-5 pt-4 pb-3 border-b border-cfo-border flex items-center gap-3 flex-shrink-0">
        <Settings size={18} className="text-cfo-blue" />
        <div>
          <div className="font-display text-[16px] font-medium text-cfo-text0">System Config</div>
          <div className="text-[11px] text-cfo-text2 mt-0.5">Cấu hình runtime: API, AI engine, ngưỡng rủi ro và workflow</div>
        </div>
        <button className="ml-auto rounded border border-cfo-border px-3 py-2 text-[11px] text-cfo-text0 hover:bg-cfo-bg2 disabled:opacity-50" onClick={() => void load()} disabled={loading}>
          <RefreshCw size={13} className={loading ? "inline animate-spin" : "inline"} /> Refresh
        </button>
      </div>

      <div className="px-5 py-4 flex-1 overflow-auto grid gap-3.5">
        {error ? <div className="rounded border border-cfo-red/40 bg-cfo-red-dim px-3 py-2 text-[12px] text-cfo-red">Lỗi kết nối: {error}</div> : null}

        <div className="grid grid-cols-4 gap-3">
          <StatusCard icon={<Activity size={15} />} label="Backend API" value={api?.status ?? "unknown"} meta={api?.version ?? "—"} ok={api?.status === "ok"} />
          <StatusCard icon={<Brain size={15} />} label="AI Engine" value={ml?.engine?.running ? "connected" : "offline"} meta={ml?.engine?.model_version ?? ml?.engine?.error ?? "—"} ok={Boolean(ml?.engine?.running)} />
          <StatusCard icon={<Database size={15} />} label="DuckDB transactions" value={new Intl.NumberFormat("vi-VN").format(summary?.total ?? 0)} meta={`Avg risk ${(summary?.avg_score ?? 0).toFixed(4)}`} ok />
          <StatusCard label="SSE" value="frontend stream" meta="SseIndicator đang dùng /api/events/stream" ok />
        </div>

        <section className="rounded border border-cfo-border bg-cfo-bg1 overflow-hidden">
          <div className="px-4 py-3 border-b border-cfo-border">
            <div className="font-display text-[13px] font-medium text-cfo-text0">AI risk thresholds</div>
            <div className="mt-1 text-[11px] text-cfo-text2">Nguồn ưu tiên: AI engine health; fallback theo backend constants.</div>
          </div>
          <div className="grid grid-cols-3 gap-3 p-4">
            <Threshold label="LOW" value={`< ${thresholds.medium.toFixed(2)}`} tone="text-cfo-green" route="Auto-pass / resolved" />
            <Threshold label="MEDIUM" value={`≥ ${thresholds.medium.toFixed(2)}`} tone="text-cfo-blue" route="Finance / Compliance worklist" />
            <Threshold label="HIGH / CRITICAL" value={`≥ ${thresholds.high.toFixed(2)} / ≥ ${thresholds.critical.toFixed(2)}`} tone="text-cfo-red" route="CFO review / escalation" />
          </div>
        </section>

        <section className="rounded border border-cfo-border bg-cfo-bg1 p-4">
          <div className="font-display text-[13px] font-medium text-cfo-text0 mb-2">Workflow counters</div>
          <div className="grid grid-cols-3 gap-3">
            {Object.entries(summary?.workflow ?? {}).map(([key, value]) => (
              <div key={key} className="rounded border border-cfo-border bg-cfo-bg0 px-3 py-2">
                <div className="text-[10px] uppercase tracking-wide text-cfo-text2">{key}</div>
                <div className="mt-1 text-[18px] text-cfo-text0">{new Intl.NumberFormat("vi-VN").format(value)}</div>
              </div>
            ))}
          </div>
        </section>
      </div>
    </>
  );
}

function StatusCard({ icon, label, value, meta, ok }: { icon?: React.ReactNode; label: string; value: string; meta: string; ok: boolean }) {
  return (
    <div className="rounded border border-cfo-border bg-cfo-bg1 px-4 py-3">
      <div className={`flex items-center gap-2 text-[10px] uppercase tracking-wide ${ok ? "text-cfo-green" : "text-cfo-red"}`}>{icon}{label}</div>
      <div className="mt-2 font-display text-[18px] font-semibold text-cfo-text0">{value}</div>
      <div className="mt-1 truncate text-[10px] text-cfo-text2">{meta}</div>
    </div>
  );
}

function Threshold({ label, value, tone, route }: { label: string; value: string; tone: string; route: string }) {
  return (
    <div className="rounded border border-cfo-border bg-cfo-bg0 px-4 py-3">
      <div className={`text-[10px] uppercase tracking-wide ${tone}`}>{label}</div>
      <div className="mt-2 font-display text-[24px] text-cfo-text0">{value}</div>
      <div className="mt-1 text-[11px] text-cfo-text2">{route}</div>
    </div>
  );
}
