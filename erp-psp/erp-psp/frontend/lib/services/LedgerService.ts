"use client";

import { ApiClient } from "./ApiClient";

export interface JournalLineCreate {
  account_id: string;
  debit?: number | string;
  credit?: number | string;
  currency?: string;
  exchange_rate?: number | string;
  memo?: string | null;
}

export interface JournalEntryCreate {
  entry_date: string;
  reference: string;
  description: string;
  created_by: string;
  lines: JournalLineCreate[];
}

export interface JournalEntryDraftCreate {
  entry_date: string;
  reference: string;
  description: string;
  lines: JournalLineCreate[];
}

export interface JournalEntry {
  id: string;
  entry_date: string;
  reference: string;
  description: string;
  created_by: string;
  status: string; // DRAFT | PENDING_APPROVAL | POSTED | REJECTED | REVERSED
  posting_date?: string | null;
  fiscal_period_id?: string | null;
  // Approval workflow
  approved_by?: string | null;
  approved_at?: string | null;
  rejected_by?: string | null;
  rejection_reason?: string | null;
  approval_level_required?: string | null;
  // Reversing
  is_reversing?: boolean;
  original_entry_id?: string | null;
  created_at: string;
  lines: Array<JournalLineCreate & { id: string; entry_id: string }>;
}

export interface TrialBalanceRow {
  code: string;
  name: string;
  account_type: string;
  total_debit: number;
  total_credit: number;
  net_balance: number;
}

export interface TrialBalance {
  as_of: string;
  currency: string;
  rows: TrialBalanceRow[];
  total_debit: number;
  total_credit: number;
  is_balanced: boolean;
}

export interface StatementRow {
  entry_date: string;
  reference: string;
  description: string;
  debit: number;
  credit: number;
  memo?: string | null;
  running_balance: number;
}

export interface AccountStatement {
  account_id: string;
  from_date: string;
  to_date: string;
  rows: StatementRow[];
  closing_balance: number;
}

export interface FiscalPeriod {
  id: string;
  period_name: string;
  start_date: string;
  end_date: string;
  status: "OPEN" | "LOCKED" | "CLOSED";
  locked_by?: string | null;
  locked_at?: string | null;
  created_at: string;
}

export interface BlacklistEntry {
  id: string;
  entry_type: string;
  value: string;
  list_name: string;
  reason: string;
  severity: "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
  is_active: boolean;
  added_by: string;
  added_at: string;
  expires_at?: string | null;
}

export interface BlacklistEntryCreate {
  entry_type: string;
  value: string;
  list_name: string;
  reason: string;
  severity: string;
  expires_at?: string | null;
}

export interface AuditTrailRow {
  id: string;
  entity_type: string;
  entity_id: string;
  action: string;
  performed_by: string;
  performed_at: string;
  field_name?: string | null;
  old_value?: string | null;
  new_value?: string | null;
  reason?: string | null;
  ip_address?: string | null;
}

export interface FxRateUpsert {
  rate_date: string;
  from_currency: string;
  to_currency?: string;
  rate: number;
  source?: string;
}

export class LedgerService extends ApiClient {
  // ── Journal Entries ────────────────────────────────────────────────────────

  /** Tạo DRAFT journal entry — đi qua approval workflow */
  createDraft(payload: JournalEntryDraftCreate): Promise<JournalEntry> {
    return this.post<JournalEntry>("/api/v1/journal-entries/draft", payload);
  }

  /** Post trực tiếp — chỉ ADMIN/system */
  postJournalEntry(payload: JournalEntryCreate): Promise<JournalEntry> {
    return this.post<JournalEntry>("/api/v1/journal-entries", payload);
  }

  listJournalEntries(params?: {
    status?: string;
    from_date?: string;
    to_date?: string;
    limit?: number;
    offset?: number;
  }): Promise<JournalEntry[]> {
    return this.get<JournalEntry[]>("/api/v1/journal-entries", { params });
  }

  approveJournal(entryId: string, reason?: string): Promise<JournalEntry> {
    return this.patch<JournalEntry>(`/api/v1/journal-entries/${entryId}/approve`, { reason });
  }

  rejectJournal(entryId: string, reason: string): Promise<void> {
    return this.patch<void>(`/api/v1/journal-entries/${entryId}/reject`, { reason });
  }

  reverseJournal(entryId: string, reversal_date: string, reason: string): Promise<JournalEntry> {
    return this.post<JournalEntry>(`/api/v1/journal-entries/${entryId}/reverse`, { reversal_date, reason });
  }

  // ── Trial Balance / Statement ──────────────────────────────────────────────

  getTrialBalance(as_of: string, currency = "VND"): Promise<TrialBalance> {
    return this.get<TrialBalance>("/api/v1/trial-balance", { params: { as_of, currency } });
  }

  getAccountStatement(account_id: string, from_date: string, to_date: string): Promise<AccountStatement> {
    return this.get<AccountStatement>(`/api/v1/accounts/${account_id}/statement`, {
      params: { from_date, to_date },
    });
  }

  // ── Fiscal Periods ─────────────────────────────────────────────────────────

  listFiscalPeriods(): Promise<FiscalPeriod[]> {
    return this.get<FiscalPeriod[]>("/api/v1/fiscal-periods");
  }

  lockFiscalPeriod(periodName: string): Promise<{ detail: string }> {
    return this.patch<{ detail: string }>(`/api/v1/fiscal-periods/${periodName}/lock`, {});
  }

  unlockFiscalPeriod(periodName: string, reason: string): Promise<{ detail: string }> {
    return this.patch<{ detail: string }>(`/api/v1/fiscal-periods/${periodName}/unlock`, { reason });
  }

  // ── Blacklist ──────────────────────────────────────────────────────────────

  listBlacklist(params?: { active_only?: boolean; list_name?: string; entry_type?: string }): Promise<BlacklistEntry[]> {
    return this.get<BlacklistEntry[]>("/api/v1/blacklist", { params });
  }

  addBlacklistEntry(payload: BlacklistEntryCreate): Promise<BlacklistEntry> {
    return this.post<BlacklistEntry>("/api/v1/blacklist", payload);
  }

  deactivateBlacklistEntry(entryId: string, reason: string): Promise<{ detail: string }> {
    return this.patch<{ detail: string }>(`/api/v1/blacklist/${entryId}/deactivate?reason=${encodeURIComponent(reason)}`, {});
  }

  // ── Audit Trail ────────────────────────────────────────────────────────────

  getAuditTrail(entityType: string, entityId: string, limit = 100): Promise<AuditTrailRow[]> {
    return this.get<AuditTrailRow[]>(`/api/v1/audit-trail/${entityType}/${entityId}`, {
      params: { limit },
    });
  }

  // ── FX Rates ───────────────────────────────────────────────────────────────

  getCurrentFxRate(from_currency: string, to_currency = "VND", as_of?: string): Promise<{ rate: number; from_currency: string; to_currency: string }> {
    return this.get("/api/v1/fx-rates/current", { params: { from_currency, to_currency, as_of } });
  }

  upsertFxRate(payload: FxRateUpsert): Promise<{ id: string; rate: number }> {
    return this.post("/api/v1/fx-rates", payload);
  }

  runFxRevaluation(period_name: string, as_of_date: string): Promise<{
    run_id: string;
    net_pnl_vnd: number;
    journal_entry_id: string | null;
    lines_count: number;
    detail: string;
  }> {
    return this.post("/api/v1/fx-revaluation", { period_name, as_of_date });
  }
}
