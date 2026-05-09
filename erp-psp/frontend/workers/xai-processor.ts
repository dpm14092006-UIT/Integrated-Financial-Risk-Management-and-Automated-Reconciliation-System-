import * as Comlink from "comlink";

export interface FeatureWeight {
  feature: string;
  weight: number;
  value: number;
  direction: "increase_risk" | "neutral";
}

export interface ProcessedXAI {
  topFeatures: FeatureWeight[];
  chartData: Array<{
    name: string;
    weight: number;
    value: number;
    fill: string;
  }>;
}

const FEATURE_LABEL_MAP: Record<string, string> = {
  amount_log: "Gia tri giao dich",
  anomaly_score: "Diem bat thuong",
  lgbm_score: "Tin hieu LightGBM",
  txn_count_24h: "Tan suat 24h",
  currency_mismatch: "Lech tien te",
  circular_flag: "Vong tien",
};

const xaiWorker = {
  processXAIPayload(payload: string): ProcessedXAI {
    const raw = JSON.parse(payload);
    const featureWeights = raw.feature_weights ?? raw.xai_summary ?? [];
    return {
      topFeatures: featureWeights.slice(0, 6),
      chartData: featureWeights.map((fw: FeatureWeight) => ({
        name: FEATURE_LABEL_MAP[fw.feature] || fw.feature,
        weight: fw.weight,
        value: fw.value,
        fill: fw.direction === "increase_risk" ? "#E24B4A" : "#1D9E75",
      })),
    };
  },
};

Comlink.expose(xaiWorker);
