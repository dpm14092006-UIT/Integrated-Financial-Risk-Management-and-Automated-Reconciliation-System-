export interface IRiskScore {
  scored_at: string;
  aml_score_0_100: number;
  anomaly_score_0_100: number;
  risk_level: string;
  is_laundering_oracle?: boolean;
  reasons?: Record<string, unknown>;
}

export interface ITransaction {
  id: string;
  created_at: string;
  event_ts?: string;
  sender_account?: string;
  receiver_account?: string;
  amount?: number;
  currency?: string;
  reference?: string;
  status: string;
  is_deleted: boolean;
  risk?: IRiskScore;
}

export interface IAccount {
  account_code: string;
  account_name: string;
  parent_code?: string;
}
