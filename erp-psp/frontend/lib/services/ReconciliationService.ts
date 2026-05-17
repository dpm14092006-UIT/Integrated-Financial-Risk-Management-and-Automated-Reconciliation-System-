"use client";

import { ApiClient } from "./ApiClient";

export type MatchStatus = "MATCHED" | "PARTIAL" | "UNMATCHED" | "PENDING" | "PENDING_MANUAL";
export type ResolveAction = "accept" | "reject" | "manual";
export type BankCode = "VCB" | "CTB" | "BINANCE";

export interface ReconciliationResult {
  id: string;
  transaction_id?: string | null;
  statement_id: string;
  match_type: MatchStatus;
  difference_amount: number;
  difference_reason?: string | null;
  resolved_by?: string | null;
  assigned_to?: string | null;
  resolved_at?: string | null;
  created_at: string;
  // enriched fields the backend may or may not include
  txn_ref?: string;
  date?: string;
  amount?: number;
  currency?: string;
  bank?: string;
  description?: string;
}

export interface ReconciliationSummary {
  matched: number;
  partial: number;
  unmatched: number;
  pending_manual?: number;
  exception?: number;
  duplicate?: number;
  total: number;
  run_at: string;
}

export interface IngestResult {
  bank_code: BankCode;
  rows_imported: number;
  rows_skipped: number;
  file_path: string;
}

export interface ListResultsFilters {
  status?: MatchStatus;
  from_date?: string;
  to_date?: string;
  limit?: number;
  offset?: number;
}

export class ReconciliationService extends ApiClient {
  listResults(filters: ListResultsFilters = {}): Promise<ReconciliationResult[]> {
    return this.get<ReconciliationResult[]>("/api/v1/reconciliation/results", {
      params: filters,
    });
  }

  getSummary(filters: Pick<ListResultsFilters, "from_date" | "to_date"> = {}): Promise<ReconciliationSummary> {
    return this.get<ReconciliationSummary>("/api/v1/reconciliation/summary", {
      params: filters,
    });
  }

  run(payload: { bank_code: BankCode; from_date: string; to_date: string }): Promise<ReconciliationSummary> {
    return this.post<ReconciliationSummary>("/api/v1/reconciliation/run", payload);
  }

  async import(file: File, bank_code: BankCode, onProgress?: (pct: number) => void): Promise<IngestResult> {
    const form = new FormData();
    form.append("file", file);
    return this.post<IngestResult>("/api/v1/reconciliation/import", form, {
      params: { bank_code },
      headers: { "Content-Type": "multipart/form-data" },
      onUploadProgress: (e) => {
        if (!e.total) return;
        onProgress?.(Math.round((e.loaded / e.total) * 100));
      },
    });
  }

  resolve(id: string, action: ResolveAction): Promise<ReconciliationResult> {
    return this.patch<ReconciliationResult>(`/api/v1/reconciliation/${id}/resolve`, { action });
  }
}
