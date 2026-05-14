"use client";

import { QueryClient } from "@tanstack/react-query";

import { AuthService } from "./AuthService";
import { ReconciliationService } from "./ReconciliationService";
import { LedgerService } from "./LedgerService";
import { ARService } from "./ARService";
import { APService } from "./APService";
import { TransactionsService } from "./TransactionsService";

export { ApiError } from "./ApiClient";
export type { UserRole, AuthUser } from "./AuthService";
export type {
  MatchStatus,
  ResolveAction,
  BankCode,
  ReconciliationResult,
  ReconciliationSummary,
  IngestResult,
} from "./ReconciliationService";
export type {
  JournalEntry,
  JournalEntryCreate,
  JournalEntryDraftCreate,
  JournalLineCreate,
  TrialBalance,
  TrialBalanceRow,
  AccountStatement,
  StatementRow,
  FiscalPeriod,
  BlacklistEntry,
  BlacklistEntryCreate,
  AuditTrailRow,
  FxRateUpsert,
} from "./LedgerService";
export type { Invoice, InvoiceCreate, AgingReport } from "./ARService";
export type { Bill, BillCreate, PaymentForecast } from "./APService";
export type { TransactionRow, TransactionListResponse, TransactionPayload } from "./TransactionsService";

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60_000,
      retry: 1,
      refetchOnWindowFocus: false,
      refetchOnReconnect: false,
    },
  },
});

export const authService = new AuthService();
export const reconciliationService = new ReconciliationService();
export const ledgerService = new LedgerService();
export const arService = new ARService();
export const apService = new APService();
export const transactionsService = new TransactionsService();
