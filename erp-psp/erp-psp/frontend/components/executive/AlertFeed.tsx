"use client";

import { AlertTriangle, ShieldAlert, ShieldCheck } from "lucide-react";
import { useState } from "react";

import { formatVND } from "../../lib/formatters";
import { RiskAlertEvent, RiskLevel, useRealtimeStore } from "../../store/realtime";
import XAIModal from "./XAIModal";

export default function AlertFeed() {
  const alerts = useRealtimeStore((s) => s.alerts);
  const [selected, setSelected] = useState<RiskAlertEvent | null>(null);

  return (
    <section className="exec-panel alert-panel">
      <div className="exec-panel-header">
        <h2>Alert feed</h2>
        <span>{alerts.length} alerts</span>
      </div>
      <div className="alert-list">
        {alerts.length === 0 ? (
          <div className="empty-state">No realtime alerts yet</div>
        ) : (
          alerts.map((alert) => (
            <button className="alert-row" key={alert.event_id ?? alert.transaction_id} onClick={() => setSelected(alert)}>
              <RiskLevelIcon level={alert.risk_level} />
              <div className="alert-main">
                <p>{alert.transaction_id.slice(-8)}</p>
                <span>{formatVND(alert.amount)}</span>
              </div>
              <div className="alert-meta">
                <RiskBadge level={alert.risk_level} />
                <span>{formatRelativeTime(alert.timestamp)}</span>
              </div>
            </button>
          ))
        )}
      </div>
      <XAIModal alert={selected} onClose={() => setSelected(null)} />
    </section>
  );
}

export function RiskBadge({ level }: { level: RiskLevel }) {
  return <span className={`risk-badge risk-${level.toLowerCase()}`}>{level}</span>;
}

function RiskLevelIcon({ level }: { level: RiskLevel }) {
  if (level === "CRITICAL") return <ShieldAlert className="risk-icon critical" size={20} />;
  if (level === "HIGH") return <AlertTriangle className="risk-icon high" size={20} />;
  return <ShieldCheck className="risk-icon low" size={20} />;
}

function formatRelativeTime(value: string) {
  const diff = Math.max(0, Date.now() - new Date(value).getTime());
  const minutes = Math.floor(diff / 60000);
  if (minutes < 1) return "now";
  if (minutes < 60) return `${minutes}m`;
  return `${Math.floor(minutes / 60)}h`;
}
