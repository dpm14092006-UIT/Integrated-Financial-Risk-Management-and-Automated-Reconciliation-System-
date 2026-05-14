"use client";

import { useEffect, useState } from "react";
import { Activity, Brain, Database, RefreshCw, ShieldCheck, Sparkles, Trophy, Workflow } from "lucide-react";

import { Button } from "../../../components/ui/Button";
import { Chip } from "../../../components/ui/Chip";
import { KpiCard } from "../../../components/ui/KpiCard";
import { Panel, PanelHead, PanelTag, PanelTitle } from "../../../components/ui/Panel";

type ModelCatalogItem = {
  type?: string;
  name?: string;
  status?: string;
  phase?: string;
  description?: string;
  dataset?: string;
  latency?: string | number | null;
  auc_roc?: string | number | null;
  f1_score?: string | number | null;
  best_threshold?: string | number | null;
  precision?: string | number | null;
  recall?: string | number | null;
  source?: string;
  is_active?: boolean;
  is_training?: boolean;
  artifact?: string;
};

type MlOverviewResponse = {
  engine?: Record<string, unknown>;
  training?: Record<string, unknown>;
  report?: Record<string, unknown>;
  history_summary?: Record<string, unknown>;
  model_catalog?: ModelCatalogItem[];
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

function parseMetric(value: unknown): number | null {
  const text = String(value ?? "").replace(/[^0-9.]/g, "");
  if (!text) return null;
  const parsed = Number(text);
  return Number.isFinite(parsed) ? parsed : null;
}

function fmtMetric(value: unknown, digits = 4): string {
  const parsed = parseMetric(value);
  if (parsed == null) return asString(value);
  return parsed.toFixed(digits);
}

export default function MLModelsPage() {
  const [data, setData] = useState<MlOverviewResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await fetch("/api/v1/ml/overview", { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const payload = (await response.json()) as MlOverviewResponse;
      setData(normalizeDeep(payload));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tải dữ liệu");
      setData(null);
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
    }, 8000);
    return () => window.clearInterval(timer);
  }, []);

  const engine = (data?.engine ?? {}) as Record<string, unknown>;
  const training = (data?.training ?? {}) as Record<string, unknown>;
  const report = (data?.report ?? {}) as Record<string, unknown>;
  const summary = (data?.history_summary ?? {}) as Record<string, unknown>;
  const modelCatalog = ((data?.model_catalog ?? []) as ModelCatalogItem[]).slice();

  const versionModels = modelCatalog.filter((item) => item.type === "version");
  const componentModels = modelCatalog.filter((item) => item.type === "component");
  const activeModel =
    versionModels.find((item) => item.is_active) ??
    versionModels.find((item) => String(item.name).includes("20M")) ??
    versionModels[versionModels.length - 1];

  const latestRuntimeResult = activeModel ?? versionModels[versionModels.length - 1];
  const engineRunning = Boolean(engine.running);
  const modelLoaded = Boolean(engine.model_loaded);
  const trainingRunning = Boolean(training.running);

  const topAuc = versionModels.reduce((best, item) => {
    const metric = parseMetric(item.auc_roc);
    if (metric == null) return best;
    return best == null || metric > best ? metric : best;
  }, null as number | null);

  return (
    <>
      <div className="px-5 pt-4 pb-3 border-b border-cfo-border flex items-center gap-3 flex-shrink-0">
        <div>
          <div className="font-display text-[16px] font-medium text-cfo-text0">ML Models</div>
          <div className="text-[11px] text-cfo-text2 mt-0.5">
            Toàn bộ model theo lịch sử, kết quả gần nhất và trạng thái runtime hiện tại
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
            Không tải được dữ liệu ML models: {error}
          </div>
        ) : null}

        <div className="grid grid-cols-[1.35fr_0.65fr] gap-3">
          <div className="rounded border border-cfo-border bg-[radial-gradient(circle_at_top_left,rgba(30,144,255,0.18),transparent_32%),radial-gradient(circle_at_bottom_right,rgba(0,212,168,0.14),transparent_28%),#0f1824] p-4">
            <div className="flex items-start justify-between gap-4">
              <div>
                <div className="text-[10px] uppercase tracking-[0.18em] text-cfo-blue">Current result source</div>
                <div className="mt-2 text-[28px] font-semibold text-cfo-text0">{asString(latestRuntimeResult?.name)}</div>
                <div className="mt-2 max-w-[680px] text-[12px] leading-relaxed text-cfo-text1">
                  Màn hình này ưu tiên kết quả đang chạy ở runtime. Nếu chưa có kết quả mới hơn, hệ thống dùng kết quả gần nhất
                  trong `training_history.json` và `v4_20m_report.json` để hiển thị tạm.
                </div>
                <div className="mt-4 flex flex-wrap gap-2">
                  <Chip theme="dark" variant={engineRunning ? "matched" : "unmatched"}>
                    {engineRunning ? "Engine running" : "Engine offline"}
                  </Chip>
                  {trainingRunning ? <Chip theme="dark" variant="partial">Training</Chip> : null}
                  <Chip theme="dark" variant={modelLoaded ? "approved" : "draft"}>
                    {modelLoaded ? "Model loaded" : "Model not loaded"}
                  </Chip>
                  <Chip theme="dark" variant="sent">{asString(engine.model_version ?? report.model_version)}</Chip>
                </div>
              </div>
              <div className="min-w-[220px] rounded border border-cfo-border bg-cfo-bg1/80 p-3">
                <div className="text-[10px] uppercase tracking-wide text-cfo-text2">Runtime health</div>
                <div className="mt-2 flex items-center gap-2">
                  <span className={`h-2.5 w-2.5 rounded-full ${engineRunning ? "bg-cfo-green" : "bg-cfo-red"}`} />
                  <span className={`text-[14px] font-medium ${engineRunning ? "text-cfo-green" : "text-cfo-red"}`}>
                    {engineRunning ? "Online" : "Offline"}
                  </span>
                </div>
                <div className="mt-2 text-[11px] text-cfo-text2">URL: {asString(engine.url)}</div>
                <div className="mt-3 grid grid-cols-2 gap-2 text-[10px]">
                  <MiniStat label="Versions" value={String(versionModels.length)} tone="text-cfo-amber" />
                  <MiniStat label="Components" value={String(componentModels.length)} tone="text-cfo-blue" />
                  <MiniStat label="Updated" value={asString(summary.updated_at)} tone="text-cfo-text0" />
                  <MiniStat
                    label="Training"
                    value={trainingRunning ? asString(training.target, "running").toUpperCase() : "IDLE"}
                    tone={trainingRunning ? "text-cfo-amber" : "text-cfo-green"}
                  />
                </div>
              </div>
            </div>
          </div>

          <Panel theme="dark">
            <PanelHead theme="dark">
              <PanelTitle theme="dark">Latest active result</PanelTitle>
              <PanelTag variant="live">PINNED</PanelTag>
            </PanelHead>
            <div className="p-3.5 grid grid-cols-1 gap-2.5">
              <InfoTile icon={<Trophy size={15} />} label="AUC-ROC" value={fmtMetric(latestRuntimeResult?.auc_roc)} tone="text-cfo-green" />
              <InfoTile icon={<Activity size={15} />} label="F1 score" value={fmtMetric(latestRuntimeResult?.f1_score)} tone="text-cfo-amber" />
              <InfoTile icon={<ShieldCheck size={15} />} label="Threshold" value={fmtMetric(latestRuntimeResult?.best_threshold)} tone="text-cfo-blue" />
              <InfoTile icon={<Database size={15} />} label="Dataset" value={asString(latestRuntimeResult?.dataset)} tone="text-cfo-text0" />
            </div>
          </Panel>
        </div>

        <div className="grid grid-cols-4 gap-2.5">
          <KpiCard accent="teal" label="BEST AUC" value={topAuc != null ? topAuc.toFixed(4) : "N/A"} meta="all model versions" />
          <KpiCard accent="amber" label="ACTIVE F1" value={fmtMetric(latestRuntimeResult?.f1_score)} meta={asString(latestRuntimeResult?.name)} />
          <KpiCard accent="blue" label="VERSIONS" value={String(versionModels.length)} meta="historical generations" />
          <KpiCard
            accent="red"
            label="TRAINING"
            value={trainingRunning ? "RUNNING" : "IDLE"}
            meta={trainingRunning ? asString(training.target, "runtime target").toUpperCase() : "no active process"}
          />
        </div>

        <div className="grid grid-cols-[1.05fr_0.95fr] gap-3">
          <Panel theme="dark">
            <PanelHead theme="dark">
              <PanelTitle theme="dark">Model generations</PanelTitle>
              <PanelTag variant="ai">HISTORY</PanelTag>
            </PanelHead>
            <div className="overflow-auto">
              <table className="w-full border-collapse text-[10px]">
                <thead>
                  <tr>
                    <th className="tbl-head text-cfo-text2 bg-cfo-bg1">Version</th>
                    <th className="tbl-head text-cfo-text2 bg-cfo-bg1">AUC</th>
                    <th className="tbl-head text-cfo-text2 bg-cfo-bg1">F1</th>
                    <th className="tbl-head text-cfo-text2 bg-cfo-bg1">Threshold</th>
                    <th className="tbl-head text-cfo-text2 bg-cfo-bg1">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {versionModels.map((item, index) => (
                    <tr key={`${item.name}-${index}`} className="border-b border-cfo-border last:border-b-0">
                      <td className="tbl-cell">
                        <div className="text-cfo-text0 font-medium">{asString(item.name)}</div>
                        <div className="text-[10px] text-cfo-text2">{asString(item.phase)}</div>
                      </td>
                      <td className="tbl-cell text-cfo-green">{fmtMetric(item.auc_roc)}</td>
                      <td className="tbl-cell text-cfo-amber">{fmtMetric(item.f1_score)}</td>
                      <td className="tbl-cell text-cfo-blue">{fmtMetric(item.best_threshold)}</td>
                      <td className="tbl-cell">
                        <Chip
                          theme="dark"
                          variant={item.is_training ? "partial" : item.is_active ? "matched" : mapStatusToChip(asString(item.status))}
                        >
                          {item.is_training ? "Training" : item.is_active ? "Active" : asString(item.status)}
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
              <PanelTitle theme="dark">Model roster</PanelTitle>
              <PanelTag variant="live">ALL COMPONENTS</PanelTag>
            </PanelHead>
            <div className="p-3.5 grid grid-cols-1 gap-2.5">
              {componentModels.map((item, index) => (
                <div key={`${item.name}-${index}`} className="rounded border border-cfo-border bg-cfo-bg2 p-3">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <div className="flex items-center gap-2">
                        <div className="text-[12px] font-medium text-cfo-text0">{asString(item.name)}</div>
                        <Chip
                          theme="dark"
                          variant={item.is_training ? "partial" : item.is_active ? "approved" : mapStatusToChip(asString(item.status))}
                        >
                          {item.is_training ? "Training" : item.is_active ? "Live" : asString(item.status)}
                        </Chip>
                      </div>
                      <div className="mt-1 text-[10px] text-cfo-text2">{asString(item.phase)} · {asString(item.source)}</div>
                    </div>
                    <div className="text-right">
                      <div className="text-[10px] text-cfo-text2">Val/Test AUC</div>
                      <div className="text-[13px] font-medium text-cfo-green">{fmtMetric(item.auc_roc)}</div>
                    </div>
                  </div>
                  <div className="mt-2 text-[11px] leading-relaxed text-cfo-text1">{asString(item.description)}</div>
                  <div className="mt-3 grid grid-cols-4 gap-2 text-[10px]">
                    <MiniStat label="F1" value={fmtMetric(item.f1_score)} tone="text-cfo-amber" />
                    <MiniStat label="Precision" value={fmtMetric(item.precision)} tone="text-cfo-blue" />
                    <MiniStat label="Recall" value={fmtMetric(item.recall)} tone="text-cfo-green" />
                    <MiniStat label="Latency" value={asString(item.latency)} tone="text-cfo-text0" />
                  </div>
                  {item.artifact ? <div className="mt-2 text-[10px] text-fuchsia-300 break-all">{item.artifact}</div> : null}
                </div>
              ))}
            </div>
          </Panel>
        </div>

        <Panel theme="dark">
          <PanelHead theme="dark">
            <PanelTitle theme="dark">Result waiting policy</PanelTitle>
            <PanelTag variant="ai">FALLBACK DISPLAY</PanelTag>
          </PanelHead>
          <div className="p-3.5 grid grid-cols-3 gap-3">
            <PolicyCard
              icon={<Workflow size={16} />}
              title="Ưu tiên runtime"
              body="Nếu AI engine đang chạy và có model active, màn hình sẽ ưu tiên version đó."
            />
            <PolicyCard
              icon={<Sparkles size={16} />}
              title="Lấy kết quả gần nhất"
              body="Khi chưa có report mới hơn, hệ thống dùng metrics gần nhất trong training history hoặc v4_20m report."
            />
            <PolicyCard
              icon={<Brain size={16} />}
              title="Giữ đủ roster"
              body="Toàn bộ model version, base model, meta model và fallback đều được giữ lại để theo dõi."
            />
          </div>
        </Panel>
      </div>
    </>
  );
}

function mapStatusToChip(status: string) {
  const normalized = status.toLowerCase();
  if (normalized.includes("best") || normalized.includes("production")) return "matched";
  if (normalized.includes("candidate") || normalized.includes("baseline")) return "partial";
  if (normalized.includes("deprecated") || normalized.includes("offline")) return "unmatched";
  if (normalized.includes("fallback") || normalized.includes("legacy")) return "draft";
  return "approved";
}

function MiniStat({ label, value, tone }: { label: string; value: string; tone: string }) {
  return (
    <div className="rounded border border-cfo-border bg-cfo-bg2 px-2.5 py-2">
      <div className="text-[9px] uppercase tracking-wide text-cfo-text2">{label}</div>
      <div className={`mt-1 text-[11px] font-medium ${tone}`}>{value}</div>
    </div>
  );
}

function InfoTile({
  icon,
  label,
  value,
  tone,
}: {
  icon: React.ReactNode;
  label: string;
  value: string;
  tone: string;
}) {
  return (
    <div className="rounded border border-cfo-border bg-cfo-bg2 p-3">
      <div className={`flex items-center gap-2 text-[10px] uppercase tracking-wide ${tone}`}>
        {icon}
        {label}
      </div>
      <div className="mt-1 text-[13px] font-medium text-cfo-text0 break-all">{value}</div>
    </div>
  );
}

function PolicyCard({ icon, title, body }: { icon: React.ReactNode; title: string; body: string }) {
  return (
    <div className="rounded border border-cfo-border bg-cfo-bg2 p-3">
      <div className="flex items-center gap-2 text-cfo-blue">
        {icon}
        <div className="text-[11px] font-medium text-cfo-text0">{title}</div>
      </div>
      <div className="mt-2 text-[11px] leading-relaxed text-cfo-text1">{body}</div>
    </div>
  );
}
