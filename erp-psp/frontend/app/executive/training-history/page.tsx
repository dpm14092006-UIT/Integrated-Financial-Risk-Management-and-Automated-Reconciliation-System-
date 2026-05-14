"use client";

import { useEffect, useMemo, useState } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Activity,
  Cpu,
  GitBranch,
  RefreshCw,
  ShieldCheck,
  TimerReset,
  Trophy,
  Waves,
} from "lucide-react";

import { Button } from "../../../components/ui/Button";
import { Chip } from "../../../components/ui/Chip";
import { KpiCard } from "../../../components/ui/KpiCard";
import { Panel, PanelHead, PanelTag, PanelTitle } from "../../../components/ui/Panel";

type TrainingHistoryResponse = {
  history?: Record<string, unknown>;
  reports?: {
    v4_20m?: Record<string, unknown>;
  };
};

type MlOverviewResponse = {
  engine?: Record<string, unknown>;
};

type VersionItem = {
  version: string;
  time: string;
  status: string;
  description: string;
  commit: string;
  auc: string;
  f1: string;
  latency: string;
  notes: string[];
};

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

function asString(value: unknown, fallback = "N/A"): string {
  if (value == null) return fallback;
  const text = String(value).trim();
  return text || fallback;
}

function asArray(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function parseMetric(metric: string): number | null {
  const cleaned = metric.replace(/[^0-9.]/g, "");
  if (!cleaned) return null;
  const parsed = Number(cleaned);
  return Number.isFinite(parsed) ? parsed : null;
}

function metricTrend(values: (number | null)[]): { dir: "up" | "down" | "neutral"; text: string } | undefined {
  const actual = values.filter((item): item is number => item != null);
  if (actual.length < 2) return undefined;
  const delta = actual[actual.length - 1] - actual[0];
  if (Math.abs(delta) < 0.0001) return { dir: "neutral", text: "0.000" };
  return {
    dir: delta > 0 ? "up" : "down",
    text: `${delta > 0 ? "+" : ""}${delta.toFixed(3)}`,
  };
}

export default function TrainingHistoryPage() {
  const [data, setData] = useState<TrainingHistoryResponse | null>(null);
  const [overview, setOverview] = useState<MlOverviewResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [historyResponse, overviewResponse] = await Promise.all([
        fetch("/api/v1/ml/training-history", { cache: "no-store" }),
        fetch("/api/v1/ml/overview", { cache: "no-store" }),
      ]);
      if (!historyResponse.ok) throw new Error(`training-history HTTP ${historyResponse.status}`);
      if (!overviewResponse.ok) throw new Error(`overview HTTP ${overviewResponse.status}`);
      const historyPayload = (await historyResponse.json()) as TrainingHistoryResponse;
      const overviewPayload = (await overviewResponse.json()) as MlOverviewResponse;
      setData(normalizeDeep(historyPayload));
      setOverview(normalizeDeep(overviewPayload));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tải dữ liệu");
      setData(null);
      setOverview(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        void load();
      }
    }, 15000);
    return () => window.clearInterval(timer);
  }, []);

  const versions = useMemo<VersionItem[]>(() => {
    const items = asArray(data?.history?.["phiên_bản"]);
    return items.map((entry) => {
      const item = entry as Record<string, unknown>;
      const performance = (item["hiệu_năng"] ?? {}) as Record<string, unknown>;
      return {
        version: asString(item.version),
        time: asString(item["thời_điểm"]),
        status: asString(item["trạng_thái"]),
        description: asString(item["mô_tả"]),
        commit: asString(item["commit_liên_quan"]),
        auc: asString(performance.auc_roc),
        f1: asString(performance.f1_score),
        latency: asString(performance.latency ?? performance["độ_trễ"]),
        notes: asArray(item["ưu_điểm"]).map((note) => asString(note)).filter((note) => note !== "N/A"),
      };
    });
  }, [data]);

  const chartData = useMemo(
    () =>
      versions.map((item, index) => ({
        index: index + 1,
        version: item.version.replace(/\s+—.+$/, ""),
        auc: parseMetric(item.auc),
        f1: parseMetric(item.f1),
        latency: parseMetric(item.latency),
      })),
    [versions],
  );

  const bestAuc = useMemo(
    () =>
      chartData.reduce((best, item) => {
        if (item.auc == null) return best;
        return best == null || item.auc > best ? item.auc : best;
      }, null as number | null),
    [chartData],
  );

  const bestF1 = useMemo(
    () =>
      chartData.reduce((best, item) => {
        if (item.f1 == null) return best;
        return best == null || item.f1 > best ? item.f1 : best;
      }, null as number | null),
    [chartData],
  );

  const report = (data?.reports?.v4_20m ?? {}) as Record<string, unknown>;
  const engine = (overview?.engine ?? {}) as Record<string, unknown>;
  const latestVersion = versions[versions.length - 1];
  const aucTrend = metricTrend(chartData.map((item) => item.auc));
  const f1Trend = metricTrend(chartData.map((item) => item.f1));
  const engineRunning = Boolean(engine.running);
  const modelLoaded = Boolean(engine.model_loaded);

  return (
    <>
      <div className="px-5 pt-4 pb-3 border-b border-cfo-border flex items-center gap-3 flex-shrink-0">
        <div>
          <div className="font-display text-[16px] font-medium text-cfo-text0">Training History</div>
          <div className="text-[11px] text-cfo-text2 mt-0.5">
            Lịch sử huấn luyện mô hình, hiệu năng theo phiên bản và trạng thái engine đang phục vụ
          </div>
        </div>
        <div className="ml-auto flex items-center gap-2">
          <Button theme="dark" variant="secondary" onClick={() => void load()} disabled={loading}>
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
            Tải lại
          </Button>
        </div>
      </div>

      <div className="px-5 py-4 flex-1 overflow-auto flex flex-col gap-3.5">
        {error ? (
          <div className="rounded border border-cfo-red/40 bg-cfo-red-dim px-3 py-2 text-[12px] text-cfo-red">
            Không tải được dữ liệu training history: {error}
          </div>
        ) : null}

        <div className="grid grid-cols-[1.15fr_0.85fr] gap-3">
          <div className="rounded border border-cfo-border bg-[radial-gradient(circle_at_top_left,rgba(30,144,255,0.16),transparent_32%),radial-gradient(circle_at_bottom_right,rgba(245,166,35,0.12),transparent_30%),#0f1824] p-4">
            <div className="text-[10px] uppercase tracking-[0.18em] text-cfo-blue">Training overview</div>
            <div className="mt-2 flex items-end gap-3">
              <div className="text-[30px] font-semibold text-cfo-text0">{versions.length}</div>
              <div className="pb-1 text-[12px] text-cfo-text1">phiên bản trong lịch sử huấn luyện</div>
            </div>
            <div className="mt-3 max-w-[760px] text-[12px] leading-relaxed text-cfo-text1">
              Màn hình này tập trung vào tiến hóa hiệu năng qua từng lần train, điểm mạnh của từng candidate và trạng
              thái AI engine đang chạy để đối chiếu với bundle đang deploy.
            </div>
            <div className="mt-4 flex flex-wrap gap-2">
              <Chip theme="dark" variant={engineRunning ? "matched" : "unmatched"}>
                {engineRunning ? "Engine running" : "Engine offline"}
              </Chip>
              <Chip theme="dark" variant={modelLoaded ? "approved" : "draft"}>
                {modelLoaded ? "Model loaded" : "Model not loaded"}
              </Chip>
              <Chip theme="dark" variant="sent">
                {asString(engine.model_version ?? report.model_version)}
              </Chip>
            </div>
          </div>

          <Panel theme="dark">
            <PanelHead theme="dark">
              <PanelTitle theme="dark">Engine running</PanelTitle>
              <PanelTag variant="live">SERVING</PanelTag>
            </PanelHead>
            <div className="p-3.5 flex flex-col gap-3">
              <div className="rounded border border-cfo-border bg-cfo-bg2 px-3 py-3">
                <div className="flex items-center gap-3">
                  <div className={`w-10 h-10 rounded-sm flex items-center justify-center ${engineRunning ? "bg-cfo-green-dim text-cfo-green" : "bg-cfo-red-dim text-cfo-red"}`}>
                    <Cpu size={18} />
                  </div>
                  <div>
                    <div className={`text-[14px] font-medium ${engineRunning ? "text-cfo-green" : "text-cfo-red"}`}>
                      {engineRunning ? "Engine đang hoạt động" : "Engine đang offline"}
                    </div>
                    <div className="text-[11px] text-cfo-text2">
                      {modelLoaded ? "Model đã load vào runtime" : "Runtime chưa load model"}
                    </div>
                  </div>
                </div>
              </div>
              <StatusRow label="Model version" value={asString(engine.model_version ?? report.model_version)} tone="text-cfo-blue" />
              <StatusRow label="Health status" value={asString(engine.status)} tone="text-cfo-amber" />
              <StatusRow label="Endpoint" value={asString(engine.url)} tone="text-cfo-text1" />
            </div>
          </Panel>
        </div>

        <div className="grid grid-cols-4 gap-2.5">
          <KpiCard
            accent="blue"
            label="MODEL VERSIONS"
            value={String(versions.length)}
            meta={asString(data?.history?.["cập_nhật_lần_cuối"])}
            spark={chartData.map((item) => item.index)}
          />
          <KpiCard
            accent="teal"
            label="BEST AUC"
            value={bestAuc != null ? bestAuc.toFixed(4) : "N/A"}
            trend={aucTrend}
            meta="toàn bộ lịch sử"
            spark={chartData.map((item) => item.auc ?? 0)}
          />
          <KpiCard
            accent="amber"
            label="BEST F1"
            value={bestF1 != null ? bestF1.toFixed(4) : "N/A"}
            trend={f1Trend}
            meta={latestVersion?.version ?? "N/A"}
            spark={chartData.map((item) => item.f1 ?? 0)}
          />
          <KpiCard
            accent="red"
            label="ENGINE STATE"
            value={engineRunning ? "RUNNING" : "OFFLINE"}
            meta={modelLoaded ? "runtime ready" : "model missing"}
          />
        </div>

        <div className="grid grid-cols-[1.35fr_0.95fr] gap-2.5">
          <Panel theme="dark" className="flex flex-col">
            <PanelHead theme="dark">
              <PanelTitle theme="dark">Performance evolution</PanelTitle>
              <PanelTag variant="ai">TRAINING METRICS</PanelTag>
              <div className="ml-auto text-[10px] text-cfo-text2">AUC và F1 theo từng phiên bản</div>
            </PanelHead>
            <div className="px-3.5 py-3 h-[280px]">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={chartData} margin={{ top: 10, right: 10, left: -15, bottom: 0 }}>
                  <CartesianGrid stroke="#1e304844" />
                  <XAxis dataKey="version" tick={{ fill: "#6fa4ff", fontSize: 9 }} axisLine={false} tickLine={false} interval={0} />
                  <YAxis tick={{ fill: "#9ab4c9", fontSize: 9 }} axisLine={false} tickLine={false} domain={[0, 1]} />
                  <Tooltip
                    contentStyle={{
                      background: "#0d1520",
                      border: "1px solid #1e3048",
                      fontSize: 10,
                      color: "#e8f0f8",
                    }}
                  />
                  <Line type="monotone" dataKey="auc" stroke="#00d4a8" strokeWidth={2.25} dot={{ r: 3 }} />
                  <Line type="monotone" dataKey="f1" stroke="#f5a623" strokeWidth={2.25} dot={{ r: 3 }} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </Panel>

          <Panel theme="dark">
            <PanelHead theme="dark">
              <PanelTitle theme="dark">v4_20m spotlight</PanelTitle>
              <PanelTag variant="live">CURRENT SOURCE</PanelTag>
            </PanelHead>
            <div className="p-3.5 flex flex-col gap-2.5">
              <SpotlightRow icon={Trophy} label="AUC-ROC" value={asString(report.auc_roc)} accent="text-cfo-green" progress={parseMetric(asString(report.auc_roc))} />
              <SpotlightRow icon={Activity} label="F1 score" value={asString(report.f1_score)} accent="text-cfo-amber" progress={parseMetric(asString(report.f1_score))} />
              <SpotlightRow icon={ShieldCheck} label="Threshold" value={asString(report.best_threshold)} accent="text-cfo-blue" progress={parseMetric(asString(report.best_threshold))} />
              <SpotlightRow icon={GitBranch} label="Dataset" value={asString(report.dataset)} accent="text-fuchsia-300" />
              <div className="rounded border border-cfo-border bg-cfo-bg2 px-3 py-2.5 text-[11px] text-cfo-text1 leading-relaxed">
                Nguồn hiển thị lấy từ lịch sử huấn luyện trong `claude/focused-chatelet-8c0003` và báo cáo `v4_20m_report.json`.
              </div>
            </div>
          </Panel>
        </div>

        <div className="grid grid-cols-[1.15fr_1fr] gap-2.5">
          <Panel theme="dark">
            <PanelHead theme="dark">
              <PanelTitle theme="dark">Version timeline</PanelTitle>
              <PanelTag variant="ai">MODEL LIFECYCLE</PanelTag>
            </PanelHead>
            <div className="divide-y divide-cfo-border">
              {versions.map((item, index) => (
                <div key={`${item.version}-${index}`} className="px-3.5 py-3 flex gap-3">
                  <div className="flex flex-col items-center">
                    <div className="w-8 h-8 rounded-full bg-cfo-blue-dim text-cfo-blue flex items-center justify-center text-[11px] font-medium">
                      {index + 1}
                    </div>
                    {index < versions.length - 1 ? <div className="w-px flex-1 bg-cfo-border mt-2" /> : null}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <div className="text-[13px] font-medium text-cfo-text0">{item.version}</div>
                      <Chip theme="dark" variant={statusToChip(item.status)}>
                        {item.status}
                      </Chip>
                    </div>
                    <div className="text-[10px] text-sky-300 mt-1">
                      {item.time} · commit {item.commit}
                    </div>
                    <div className="text-[12px] text-cfo-text1 mt-2 leading-relaxed">{item.description}</div>
                    <div className="flex gap-2 mt-2 flex-wrap">
                      <InlineMetric label="AUC" value={item.auc} color="text-cfo-green" />
                      <InlineMetric label="F1" value={item.f1} color="text-cfo-amber" />
                      <InlineMetric label="Latency" value={item.latency} color="text-fuchsia-300" />
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </Panel>

          <Panel theme="dark">
            <PanelHead theme="dark">
              <PanelTitle theme="dark">Metric radar</PanelTitle>
              <PanelTag variant="live">LATEST SNAPSHOT</PanelTag>
            </PanelHead>
            <div className="grid grid-cols-2 gap-3 p-3.5">
              <MetricGauge label="AUC" value={parseMetric(latestVersion?.auc ?? "")} accent="#00d4a8" icon={<Trophy size={14} />} />
              <MetricGauge label="F1" value={parseMetric(latestVersion?.f1 ?? "")} accent="#f5a623" icon={<Activity size={14} />} />
              <MetricGauge label="Threshold" value={parseMetric(asString(report.best_threshold))} accent="#1e90ff" icon={<ShieldCheck size={14} />} />
              <MetricGauge label="Latency" value={normalizeLatency(parseMetric(latestVersion?.latency ?? ""))} accent="#a855f7" icon={<TimerReset size={14} />} />
            </div>
          </Panel>
        </div>

        <div className="grid grid-cols-[1fr_1fr] gap-2.5">
          <Panel theme="dark">
            <PanelHead theme="dark">
              <PanelTitle theme="dark">Comparison matrix</PanelTitle>
              <PanelTag variant="live">EXEC SUMMARY</PanelTag>
            </PanelHead>
            <div className="overflow-auto">
              <table className="w-full border-collapse text-[10px]">
                <thead>
                  <tr>
                    <th className="tbl-head text-cfo-text2 bg-cfo-bg1">Version</th>
                    <th className="tbl-head text-cfo-text2 bg-cfo-bg1">AUC</th>
                    <th className="tbl-head text-cfo-text2 bg-cfo-bg1">F1</th>
                    <th className="tbl-head text-cfo-text2 bg-cfo-bg1">Latency</th>
                    <th className="tbl-head text-cfo-text2 bg-cfo-bg1">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {versions.map((item, index) => (
                    <tr key={`${item.version}-table-${index}`} className="border-b border-cfo-border last:border-b-0">
                      <td className="tbl-cell text-cfo-text0 font-medium">{item.version}</td>
                      <td className="tbl-cell"><MetricBar value={parseMetric(item.auc)} accent="bg-cfo-green" text={item.auc} /></td>
                      <td className="tbl-cell"><MetricBar value={parseMetric(item.f1)} accent="bg-cfo-amber" text={item.f1} /></td>
                      <td className="tbl-cell text-fuchsia-300">{item.latency}</td>
                      <td className="tbl-cell">
                        <Chip theme="dark" variant={statusToChip(item.status)}>
                          {item.status}
                        </Chip>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>

          <Panel theme="dark">
            <PanelHead theme="dark">
              <PanelTitle theme="dark">Key notes</PanelTitle>
              <PanelTag variant="ai">WHY IT CHANGED</PanelTag>
            </PanelHead>
            <div className="grid grid-cols-1 gap-3 p-3.5">
              {versions.slice(-3).reverse().map((item, index) => (
                <div key={`${item.version}-notes-${index}`} className="rounded border border-cfo-border bg-cfo-bg2 p-3">
                  <div className="flex items-center justify-between gap-2">
                    <div className="text-[11px] font-medium text-cfo-text0">{item.version}</div>
                    <Chip theme="dark" variant={statusToChip(item.status)}>
                      {item.status}
                    </Chip>
                  </div>
                  <div className="text-[10px] text-sky-300 mt-1">{item.time}</div>
                  <div className="mt-2 flex flex-col gap-1.5">
                    {(item.notes.length ? item.notes : [item.description]).slice(0, 3).map((note, noteIndex) => (
                      <div key={`${item.version}-note-${noteIndex}`} className="text-[11px] text-cfo-text1 leading-relaxed">
                        {note}
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </Panel>
        </div>

        <Panel theme="dark">
          <PanelHead theme="dark">
            <PanelTitle theme="dark">Training cadence</PanelTitle>
            <PanelTag variant="ai">RHYTHM</PanelTag>
          </PanelHead>
          <div className="px-3.5 py-3 h-[180px]">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={chartData}>
                <defs>
                  <linearGradient id="latencyFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#1e90ff" stopOpacity={0.35} />
                    <stop offset="100%" stopColor="#1e90ff" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="#1e304844" />
                <XAxis dataKey="version" tick={{ fill: "#a78bfa", fontSize: 9 }} axisLine={false} tickLine={false} interval={0} />
                <YAxis tick={{ fill: "#9ab4c9", fontSize: 9 }} axisLine={false} tickLine={false} />
                <Tooltip
                  contentStyle={{
                    background: "#0d1520",
                    border: "1px solid #1e3048",
                    fontSize: 10,
                    color: "#e8f0f8",
                  }}
                />
                <Area type="monotone" dataKey="latency" stroke="#a855f7" fill="url(#latencyFill)" strokeWidth={2} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </Panel>
      </div>
    </>
  );
}

function statusToChip(status: string) {
  const normalized = status.toLowerCase();
  if (normalized.includes("fallback")) return "draft";
  if (normalized.includes("best")) return "matched";
  if (normalized.includes("candidate")) return "partial";
  if (normalized.includes("deprecated")) return "unmatched";
  if (normalized.includes("legacy")) return "draft";
  return "approved";
}

function normalizeLatency(value: number | null): number | null {
  if (value == null) return null;
  return value > 1 ? Math.min(value / 100, 1) : value;
}

function StatusRow({ label, value, tone }: { label: string; value: string; tone: string }) {
  return (
    <div className="flex items-start justify-between gap-3 rounded border border-cfo-border bg-cfo-bg2 px-3 py-2.5">
      <div className="text-[11px] text-cfo-text2">{label}</div>
      <div className={`text-[11px] font-medium text-right break-all ${tone}`}>{value}</div>
    </div>
  );
}

function InlineMetric({ label, value, color }: { label: string; value: string; color: string }) {
  return (
    <div className="rounded border border-cfo-border bg-cfo-bg2 px-2 py-1.5 text-[10px]">
      <span className="text-cfo-text2 uppercase tracking-wide">{label}</span>{" "}
      <span className={color}>{value}</span>
    </div>
  );
}

function MetricBar({ value, accent, text }: { value: number | null; accent: string; text: string }) {
  const width = value == null ? 0 : Math.max(8, Math.min(value * 100, 100));
  return (
    <div className="flex items-center gap-2 min-w-[120px]">
      <div className="h-2 flex-1 rounded-full bg-cfo-bg2 overflow-hidden">
        <div className={`h-full ${accent}`} style={{ width: `${width}%` }} />
      </div>
      <span className="text-cfo-text0 tabular-nums">{text}</span>
    </div>
  );
}

function MetricGauge({
  label,
  value,
  accent,
  icon,
}: {
  label: string;
  value: number | null;
  accent: string;
  icon: React.ReactNode;
}) {
  const normalized = value == null ? 0 : Math.max(0, Math.min(value, 1));
  return (
    <div className="rounded border border-cfo-border bg-cfo-bg2 p-3 flex items-center gap-3">
      <div className="w-16 h-16 relative">
        <svg viewBox="0 0 36 36" className="w-16 h-16">
          <path d="M18 2 a 16 16 0 1 1 0 32 a 16 16 0 1 1 0 -32" fill="none" stroke="#152638" strokeWidth="3" />
          <path
            d="M18 2 a 16 16 0 1 1 0 32 a 16 16 0 1 1 0 -32"
            fill="none"
            stroke={accent}
            strokeWidth="3"
            strokeDasharray={`${normalized * 100}, 100`}
          />
        </svg>
        <div className="absolute inset-0 flex items-center justify-center text-cfo-text0">{icon}</div>
      </div>
      <div className="min-w-0">
        <div className="text-[10px] uppercase tracking-wide text-cfo-text2">{label}</div>
        <div className="text-[18px] font-medium text-cfo-text0 tabular-nums">
          {value == null ? "N/A" : value.toFixed(3)}
        </div>
      </div>
    </div>
  );
}

function SpotlightRow({
  icon: Icon,
  label,
  value,
  accent,
  progress,
}: {
  icon: typeof Trophy;
  label: string;
  value: string;
  accent: string;
  progress?: number | null;
}) {
  const width = progress == null ? null : Math.max(10, Math.min(progress * 100, 100));
  return (
    <div className="rounded border border-cfo-border bg-cfo-bg2 px-3 py-2.5 flex items-center gap-3">
      <div className={`w-8 h-8 rounded-sm bg-cfo-bg0 flex items-center justify-center ${accent}`}>
        <Icon size={15} />
      </div>
      <div className="min-w-0 flex-1">
        <div className="text-[10px] uppercase tracking-wide text-cfo-text2">{label}</div>
        <div className={`text-[13px] font-medium break-words ${accent}`}>{value}</div>
        {width != null ? (
          <div className="mt-2 h-1.5 rounded-full bg-cfo-bg0 overflow-hidden">
            <div className="h-full bg-cfo-blue" style={{ width: `${width}%` }} />
          </div>
        ) : null}
      </div>
    </div>
  );
}
