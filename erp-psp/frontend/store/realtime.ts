"use client";

import { create } from "zustand";

export type RiskLevel = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";

export interface FeatureWeight {
  feature: string;
  weight: number;
  value: number;
  direction: "increase_risk" | "neutral";
}

export interface RiskAlertEvent {
  event_type?: "risk.alert";
  event_id?: string;
  timestamp: string;
  transaction_id: string;
  risk_score: number;
  risk_level: RiskLevel;
  amount: number;
  currency: string;
  xai_summary: FeatureWeight[];
  feature_weights?: FeatureWeight[];
  explanation_text?: string;
}

export interface ReconciliationEvent {
  event_type?: "recon.completed";
  timestamp?: string;
  bank_code?: string;
  matched: number;
  partial: number;
  unmatched: number;
  run_duration_seconds?: number;
}

export interface JournalPostedEvent {
  event_type?: "ledger.posted";
  timestamp?: string;
  entry_id: string;
  amount: number;
  currency: string;
  entry_type: string;
}

export interface TransactionImportEvent {
  event_type?: "transaction.import";
  event_id?: string;
  timestamp?: string;
  job_id: string;
  import_batch_id: string;
  file_name: string;
  status: "QUEUED" | "RUNNING" | "COMPLETED" | "FAILED";
  phase: string;
  parquet_rows: number;
  imported: number;
  skipped: number;
  high_cfo_review?: number;
  critical_compliance_review?: number;
}

export interface LiquidityPoint {
  hour: string;
  cashIn: number;
  cashOut: number;
  netPosition: number;
}

export interface RealtimeState {
  sseConnected: boolean;
  latest: Record<string, unknown>;
  alerts: RiskAlertEvent[];
  lastRiskAlertEvent?: RiskAlertEvent;
  lastReconEvent?: ReconciliationEvent;
  lastJournalEvent?: JournalPostedEvent;
  lastTransactionImportEvent?: TransactionImportEvent;
  liquidity: LiquidityPoint[];
  highRisk24h: number;
  pendingReconciliation: number;
  volume24h: number;
  update: (key: string, payload: unknown) => void;
  pushRiskAlert: (event: RiskAlertEvent) => void;
  applyReconciliationEvent: (event: ReconciliationEvent) => void;
  applyJournalEvent: (event: JournalPostedEvent) => void;
  applyTransactionImportEvent: (event: TransactionImportEvent) => void;
  updateLiquidity: (point: LiquidityPoint) => void;
  setLiquidity: (points: LiquidityPoint[]) => void;
  setInitialMetrics: (metrics: Partial<Pick<RealtimeState, "highRisk24h" | "pendingReconciliation" | "volume24h">>) => void;
  setSseConnected: (connected: boolean) => void;
}

export const useRealtimeStore = create<RealtimeState>((set) => ({
  sseConnected: false,
  latest: {},
  alerts: [],
  liquidity: [],
  highRisk24h: 0,
  pendingReconciliation: 0,
  volume24h: 0,
  update: (key, payload) => set((state) => ({ latest: { ...state.latest, [key]: payload } })),
  pushRiskAlert: (event) =>
    set((state) => ({
      lastRiskAlertEvent: event,
      alerts: [event, ...state.alerts].slice(0, 100),
      highRisk24h:
        event.risk_level === "HIGH" || event.risk_level === "CRITICAL"
          ? state.highRisk24h + 1
          : state.highRisk24h,
      latest: { ...state.latest, risk: event },
    })),
  applyReconciliationEvent: (event) =>
    set((state) => ({
      lastReconEvent: event,
      pendingReconciliation: event.unmatched,
      latest: { ...state.latest, reconciliation: event },
    })),
  applyJournalEvent: (event) =>
    set((state) => {
      const amount = Number(event.amount) || 0;
      const isOutflow = event.entry_type.toLowerCase().includes("paid") || event.entry_type.toLowerCase().includes("settlement");
      const hour = new Date().toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" });
      const point = {
        hour,
        cashIn: isOutflow ? 0 : amount,
        cashOut: isOutflow ? amount : 0,
        netPosition: isOutflow ? -amount : amount,
      };
      return {
        lastJournalEvent: event,
        volume24h: state.volume24h + amount,
        liquidity: [...state.liquidity.slice(-23), point],
        latest: { ...state.latest, journal: event },
      };
    }),
  applyTransactionImportEvent: (event) =>
    set((state) => ({
      lastTransactionImportEvent: event,
      latest: { ...state.latest, transactionImport: event },
    })),
  updateLiquidity: (point) => set((state) => ({ liquidity: [...state.liquidity.slice(-23), point] })),
  setLiquidity: (points) => set({ liquidity: points }),
  setInitialMetrics: (metrics) => set((state) => ({ ...state, ...metrics })),
  setSseConnected: (connected) => set({ sseConnected: connected }),
}));
