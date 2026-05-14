"use client";

import { ApiClient } from "./ApiClient";

export interface TransactionRow {
  id: string;
  txn_ref: string;
  txn_date: string;
  value_date?: string | null;
  amount: number;
  currency: string;
  channel: string;
  direction: string;
  txn_type: string;
  counterparty_bank?: string | null;
  counterparty_account?: string | null;
  merchant_code?: string | null;
  transaction_status: string;
  ledger_status: string;
  risk_status: string;
  risk_score?: number | null;
  created_at: string;
}

export interface TransactionListResponse {
  total: number;
  limit: number;
  offset: number;
  items: TransactionRow[];
}

export interface TransactionPayload {
  txn_ref: string;
  txn_date: string;
  value_date?: string | null;
  amount: number;
  currency: string;
  channel: string;
  direction: string;
  txn_type?: string;
  counterparty_bank?: string | null;
  counterparty_account?: string | null;
  merchant_code?: string | null;
  transaction_status?: string;
  ledger_status?: string;
  risk_status?: string;
  workflow_status?: string;
  compliance_status?: string;
  risk_score?: number | null;
}

export class TransactionsService extends ApiClient {
  async list(params: {
    limit?: number;
    offset?: number;
    search?: string;
    currency?: string;
    channel?: string;
    direction?: string;
  }): Promise<TransactionListResponse> {
    return this.get("/api/v1/transactions", { params });
  }

  async create(payload: TransactionPayload): Promise<TransactionRow> {
    return this.post("/api/v1/transactions", payload);
  }

  async update(id: string, payload: Partial<TransactionPayload>): Promise<TransactionRow> {
    return this.patch(`/api/v1/transactions/${id}`, payload);
  }

  async remove(id: string): Promise<void> {
    return this.delete(`/api/v1/transactions/${id}`);
  }
}
