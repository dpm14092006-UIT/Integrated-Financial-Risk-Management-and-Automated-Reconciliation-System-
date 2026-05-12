"use client";

import * as Comlink from "comlink";
import { useEffect, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import api from "../../lib/api-client";
import { RiskAlertEvent } from "../../store/realtime";
import { RiskBadge } from "./AlertFeed";

interface ProcessedXAI {
  chartData: Array<{ name: string; weight: number; value: number; fill: string }>;
}

export default function XAIModal({ alert, onClose }: { alert: RiskAlertEvent | null; onClose: () => void }) {
  const [processed, setProcessed] = useState<ProcessedXAI | null>(null);
  const rawXAIJson = useMemo(() => {
    if (!alert) return "";
    return JSON.stringify({
      feature_weights: alert.feature_weights ?? alert.xai_summary ?? [],
    });
  }, [alert]);

  useEffect(() => {
    if (!alert) return;
    let isMounted = true;
    const worker = new Worker(new URL("../../workers/xai-processor.ts", import.meta.url), { type: "module" });
    const api = Comlink.wrap<{ processXAIPayload(payload: string): Promise<ProcessedXAI> }>(worker);
    api.processXAIPayload(rawXAIJson).then((value) => {
      if (isMounted) setProcessed(value);
    });
    return () => {
      isMounted = false;
      worker.terminate();
    };
  }, [alert, rawXAIJson]);

  if (!alert) return null;

  return (
    <div className="dialog-backdrop" role="dialog" aria-modal="true">
      <div className="xai-dialog">
        <div className="dialog-header">
          <div>
            <h2>{alert.transaction_id}</h2>
            <p>Score {(alert.risk_score * 100).toFixed(1)}%</p>
          </div>
          <RiskBadge level={alert.risk_level} />
        </div>

        <ResponsiveContainer width="100%" height={320}>
          <BarChart data={processed?.chartData ?? []} layout="vertical" margin={{ left: 24, right: 48 }}>
            <CartesianGrid strokeDasharray="3 3" horizontal={false} />
            <XAxis type="number" domain={[0, 0.4]} />
            <YAxis type="category" dataKey="name" width={130} />
            <Tooltip formatter={(v, _name, item) => [`${(Number(v) * 100).toFixed(1)}% | value ${item.payload.value}`, "weight"]} />
            <Bar dataKey="weight" radius={[0, 4, 4, 0]}>
              {(processed?.chartData ?? []).map((entry) => (
                <Cell key={entry.name} fill={entry.fill} />
              ))}
              <LabelList dataKey="weight" position="right" formatter={(value: number) => `${(value * 100).toFixed(1)}%`} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>

        <pre className="xai-explanation">
          {alert.explanation_text ?? "Top contributing features explain why this transaction was escalated for review."}
        </pre>
        <div className="dialog-actions">
          <button onClick={() => api.post(`/api/v1/str-reports/generate/${alert.transaction_id}`)}>
            Tao bao cao STR
          </button>
          <button className="secondary" onClick={onClose}>
            Dong
          </button>
        </div>
      </div>
    </div>
  );
}
