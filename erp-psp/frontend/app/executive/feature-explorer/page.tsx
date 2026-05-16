"use client";

import { useEffect, useState } from "react";
import { Layers, RefreshCw, TrendingUp, BarChart3 } from "lucide-react";

import { Button } from "../../../components/ui/Button";
import { Chip } from "../../../components/ui/Chip";
import { Panel, PanelHead, PanelTitle, PanelTag } from "../../../components/ui/Panel";

type FeatureImportance = {
  feature: string;
  importance: number;
  rank?: number;
};

type FeatureExplorerResponse = {
  builtin?: { features: FeatureImportance[]; method?: string };
  permutation?: { features: FeatureImportance[]; method?: string };
  shap?: { features: FeatureImportance[]; method?: string };
  metadata?: {
    model_version?: string;
    sample_size?: number;
    computed_at?: string;
  };
};

const TABS = [
  { key: "builtin", label: "Built-in", desc: "Tree-based intrinsic importance" },
  { key: "permutation", label: "Permutation", desc: "Drop-feature impact on AUC" },
  { key: "shap", label: "SHAP", desc: "Average |SHAP value| across samples" },
] as const;

type TabKey = (typeof TABS)[number]["key"];

function ImportanceBar({ item, max }: { item: FeatureImportance; max: number }) {
  const pct = max > 0 ? (item.importance / max) * 100 : 0;
  return (
    <div className="flex items-center gap-3 py-1.5 text-[12px]">
      <div className="w-48 truncate text-cfo-text1 font-mono">{item.feature}</div>
      <div className="flex-1 h-5 bg-cfo-bg0 rounded overflow-hidden relative">
        <div
          className="h-full bg-gradient-to-r from-cfo-accent-soft to-cfo-accent transition-all"
          style={{ width: `${pct}%` }}
        />
        <div className="absolute inset-0 flex items-center px-2 text-[10px] text-cfo-text0">
          {item.importance.toFixed(4)}
        </div>
      </div>
    </div>
  );
}

export default function FeatureExplorerPage() {
  const [data, setData] = useState<FeatureExplorerResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState<TabKey>("shap");

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch("/api/v1/ml/reports/feature-explorer", {
        cache: "no-store",
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const json = (await res.json()) as FeatureExplorerResponse;
      setData(json);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const activeData = data?.[tab];
  const features = activeData?.features || [];
  const maxImportance = features.reduce(
    (m, f) => Math.max(m, f.importance || 0),
    0,
  );

  return (
    <>
      <div className="px-5 pt-4 pb-3 border-b border-cfo-border flex items-center gap-3 flex-shrink-0">
        <div className="flex-1">
          <div className="font-display text-[16px] font-medium text-cfo-text0">
            Feature Explorer
          </div>
          <div className="text-[11px] text-cfo-text2 mt-0.5">
            Tầm quan trọng features qua 3 phương pháp: Built-in, Permutation, SHAP
          </div>
        </div>
        <Button onClick={load} disabled={loading} variant="secondary">
          <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
          <span>{loading ? "Đang tải..." : "Refresh"}</span>
        </Button>
      </div>

      <div className="px-5 py-4 flex-1 overflow-auto">
        {error && (
          <Panel>
            <PanelHead>
              <PanelTitle>Lỗi</PanelTitle>
            </PanelHead>
            <div className="p-4 text-[12px] text-rose-500">
              Không tải được dữ liệu: {error}
            </div>
          </Panel>
        )}

        {data?.metadata && (
          <div className="flex items-center gap-3 mb-4 text-[11px] text-cfo-text2">
            <Chip variant="approved">
              <TrendingUp size={11} />
              <span>Model: {data.metadata.model_version || "N/A"}</span>
            </Chip>
            {data.metadata.sample_size && (
              <Chip variant="matched">
                <BarChart3 size={11} />
                <span>{data.metadata.sample_size.toLocaleString()} samples</span>
              </Chip>
            )}
            {data.metadata.computed_at && (
              <span>
                Computed: {new Date(data.metadata.computed_at).toLocaleString()}
              </span>
            )}
          </div>
        )}

        <Panel>
          <PanelHead>
            <PanelTitle>Phương pháp xếp hạng</PanelTitle>
            <PanelTag variant="ai">{TABS.length} methods</PanelTag>
          </PanelHead>
          <div className="flex gap-2 px-4 pt-3 pb-2 border-b border-cfo-border">
            {TABS.map((t) => (
              <button
                key={t.key}
                onClick={() => setTab(t.key)}
                className={`px-3 py-1.5 rounded-md text-[12px] font-medium transition-all ${
                  tab === t.key
                    ? "bg-cfo-accent text-cfo-bg0"
                    : "bg-cfo-bg0 text-cfo-text1 hover:bg-cfo-bg1"
                }`}
                title={t.desc}
              >
                {t.label}
              </button>
            ))}
          </div>
          <div className="p-4">
            <div className="text-[11px] text-cfo-text2 mb-3">
              {TABS.find((t) => t.key === tab)?.desc} — top{" "}
              {features.length} features
            </div>
            {features.length === 0 ? (
              <div className="text-center py-12 text-[12px] text-cfo-text2">
                <Layers size={32} className="mx-auto mb-2 opacity-30" />
                {loading
                  ? "Đang tải..."
                  : `Không có dữ liệu cho method "${tab}"`}
              </div>
            ) : (
              <div className="space-y-0.5">
                {features.map((f, idx) => (
                  <ImportanceBar
                    key={`${tab}-${f.feature}-${idx}`}
                    item={f}
                    max={maxImportance}
                  />
                ))}
              </div>
            )}
          </div>
        </Panel>

        <Panel className="mt-4">
          <PanelHead>
            <PanelTitle>Giải thích phương pháp</PanelTitle>
          </PanelHead>
          <div className="p-4 grid grid-cols-3 gap-4 text-[12px] text-cfo-text1">
            <div>
              <div className="font-medium mb-1">Built-in (Native)</div>
              <p className="text-[11px] text-cfo-text2">
                Tree-based importance — đếm số lần feature được dùng để split
                trong tree. Nhanh, nhưng có thể overestimate features có
                cardinality cao.
              </p>
            </div>
            <div>
              <div className="font-medium mb-1">Permutation</div>
              <p className="text-[11px] text-cfo-text2">
                Đo AUC drop khi shuffle 1 feature. Model-agnostic, phản ánh
                đóng góp THỰC vào hiệu suất predict trên test set.
              </p>
            </div>
            <div>
              <div className="font-medium mb-1">SHAP</div>
              <p className="text-[11px] text-cfo-text2">
                Shapley values — phân chia &quot;credit&quot; của 1 prediction qua các
                features dựa trên game theory. Có cả direction (+/-) và magnitude.
              </p>
            </div>
          </div>
        </Panel>
      </div>
    </>
  );
}
