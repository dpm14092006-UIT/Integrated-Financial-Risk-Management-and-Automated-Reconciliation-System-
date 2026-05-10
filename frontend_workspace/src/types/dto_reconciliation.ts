export interface IMatchResult {
  id: string;
  status: "MATCHED" | "MISMATCH" | "REVIEW";
  left_ref: string;
  right_ref: string;
  confidence: number;
}
