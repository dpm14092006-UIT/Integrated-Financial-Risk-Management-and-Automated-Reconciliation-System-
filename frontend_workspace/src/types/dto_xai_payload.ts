export interface IAttentionMask {
  feature: string;
  weight: number;
}

export interface IXAIResponse {
  transaction_id: string;
  risk_level: string;
  attention: IAttentionMask[];
}
