"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { toast } from "sonner";

import api, { queryClient } from "../lib/api-client";

export type BankCode = "VCB" | "CTB" | "BINANCE";
export type StatementStatus = "UNMATCHED" | "PARTIAL" | "MATCHED" | "PENDING";
export type Channel = "FIAT" | "EWALLET" | "CRYPTO";

export interface Transaction {
  id: string;
  transaction_id?: string;
  txn_ref?: string;
  txn_date?: string;
  date?: string;
  amount?: number;
  currency?: string;
  channel?: Channel;
  counterparty_bank?: string | null;
  counterparty_account?: string | null;
  status?: string;
  match_type?: StatementStatus | "PENDING_MANUAL" | "UNMATCHED" | "MATCHED" | "PARTIAL";
  statement_id?: string | null;
  raw_payload?: { description?: string } | string | null;
  adjustment_account?: string | null;
}

export interface BankStatement {
  id: string;
  statement_ref: string;
  bank_code?: BankCode;
  txn_date: string;
  amount: number;
  currency?: string;
  description: string;
  matched_status?: StatementStatus;
}

export interface StatementFilters {
  status?: StatementStatus;
  bank_code?: BankCode;
  from_date?: string;
  to_date?: string;
}

export function usePendingStatements(filters: StatementFilters) {
  return useQuery({
    queryKey: [
      "reconciliation",
      "statements",
      filters.status ?? "ALL",
      filters.bank_code ?? "ALL",
      filters.from_date ?? "",
      filters.to_date ?? "",
    ],
    queryFn: async () => {
      const response = await api.get<BankStatement[]>("/api/v1/reconciliation/statements", {
        baseURL: "",
        params: {
          status: filters.status,
          bank_code: filters.bank_code,
          from_date: filters.from_date,
          to_date: filters.to_date,
        },
      });
      return response.data;
    },
    staleTime: 30_000,
  });
}

interface ManualMatchPayload {
  result_id: string;
  statement_id: string;
  resolved_by: string;
  txn_id?: string;
}

export function useConfirmManualMatch(onMatch?: (txnId: string, stmtId: string) => void) {
  return useMutation({
    mutationFn: async (variables: ManualMatchPayload) => {
      const response = await api.patch(`/api/v1/reconciliation/${variables.result_id}/resolve`, {
        action: "manual",
        statement_id: variables.statement_id,
        resolved_by: variables.resolved_by,
      });
      return response.data;
    },
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({ queryKey: ["reconciliation", "unmatched"] });
      queryClient.invalidateQueries({ queryKey: ["reconciliation", "UNMATCHED"] });
      queryClient.invalidateQueries({ queryKey: ["reconciliation", "summary"] });
      toast.success("Đã khớp thành công · Bút toán đã hạch toán");
      onMatch?.(variables.txn_id ?? variables.result_id, variables.statement_id);
    },
    onError: (error) => {
      const message = error instanceof Error ? error.message : "Không thể xử lý yêu cầu";
      toast.error(`Lỗi: ${message}`);
    },
  });
}
