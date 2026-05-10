'use client';

import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';

interface TrialBalanceItem {
  accountId: string;
  code: string;
  name: string;
  type: 'ASSET' | 'LIABILITY' | 'EQUITY' | 'REVENUE' | 'EXPENSE';
  debitAmount: number;
  creditAmount: number;
  balance: number;
  balanceType: 'DEBIT' | 'CREDIT';
}

interface TrialBalanceResponse {
  asOf: string;
  currency: string;
  items: TrialBalanceItem[];
  totalDebit: number;
  totalCredit: number;
  totalAssets: number;
  totalLiabilities: number;
  totalEquity: number;
  isBalanced: boolean;
  imbalanceAmount: number;
}

interface AccountStatementLine {
  entryId: string;
  entryDate: string;
  reference: string;
  description: string;
  debit: number;
  credit: number;
  balance: number;
}

interface AccountStatementResponse {
  accountId: string;
  code: string;
  name: string;
  openingBalance: number;
  closingBalance: number;
  fromDate: string;
  toDate: string;
  totalDebit: number;
  totalCredit: number;
  lines: AccountStatementLine[];
}

interface ChartOfAccount {
  id: string;
  code: string;
  name: string;
  type: 'ASSET' | 'LIABILITY' | 'EQUITY' | 'REVENUE' | 'EXPENSE';
}

interface PostJournalEntry {
  entryDate: string;
  reference: string;
  description: string;
  lines: {
    accountId: string;
    debit: number;
    credit: number;
    currency: string;
    note?: string;
  }[];
}

export function useTrialBalance(asOf: string, currency: string) {
  return useQuery<TrialBalanceResponse>({
    queryKey: ['trial-balance', asOf, currency],
    queryFn: async () => {
      const response = await fetch(
        `/api/v1/trial-balance?as_of=${asOf}&currency=${currency}`
      );
      if (!response.ok) throw new Error('Failed to fetch trial balance');
      return response.json();
    },
    staleTime: 60 * 1000,
  });
}

export function useAccountStatement(
  accountId: string,
  fromDate: string,
  toDate: string
) {
  return useQuery<AccountStatementResponse>({
    queryKey: ['account-statement', accountId, fromDate, toDate],
    queryFn: async () => {
      const response = await fetch(
        `/api/v1/accounts/${accountId}/statement?from_date=${fromDate}&to_date=${toDate}`
      );
      if (!response.ok) throw new Error('Failed to fetch account statement');
      return response.json();
    },
    staleTime: 30 * 1000,
  });
}

export function useChartOfAccounts() {
  return useQuery<ChartOfAccount[]>({
    queryKey: ['chart-of-accounts'],
    queryFn: async () => {
      const response = await fetch('/api/v1/accounts');
      if (!response.ok) throw new Error('Failed to fetch chart of accounts');
      return response.json();
    },
    staleTime: 300 * 1000,
  });
}

export function usePostJournalEntry() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (entry: PostJournalEntry) => {
      const response = await fetch('/api/v1/journal-entries', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(entry),
      });

      if (!response.ok) {
        const error = await response.json();
        throw new Error(error.message || 'Failed to post journal entry');
      }

      return response.json();
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['trial-balance'] });
      queryClient.invalidateQueries({ queryKey: ['account-statement'] });
    },
  });
}
