"use client";

import { useMutation, useQuery } from "@tanstack/react-query";

import {
  queryClient,
  reconciliationService,
  type MatchStatus,
  type ResolveAction,
  type BankCode,
  type ReconciliationResult,
  type ReconciliationSummary,
} from "../lib/services";

export type { MatchStatus, ResolveAction, BankCode, ReconciliationResult };

// Backwards-compat alias (legacy hook consumer used `ReconciliationItem`).
export type ReconciliationItem = ReconciliationResult;

export function useReconciliationItems(status?: MatchStatus) {
  return useQuery({
    queryKey: ["reconciliation", "results", status ?? "ALL"],
    queryFn: () => reconciliationService.listResults(status ? { status, limit: 500 } : { limit: 500 }),
  });
}

export function useReconciliationSummary() {
  return useQuery<ReconciliationSummary>({
    queryKey: ["reconciliation", "summary"],
    queryFn: () => reconciliationService.getSummary(),
  });
}

export function useResolveItem() {
  return useMutation({
    mutationFn: (vars: { id: string; action: ResolveAction; status?: MatchStatus }) =>
      reconciliationService.resolve(vars.id, vars.action),
    onMutate: async (vars) => {
      if (vars.action !== "accept" && vars.action !== "reject") return {};
      const key = ["reconciliation", "results", vars.status ?? "ALL"];
      await queryClient.cancelQueries({ queryKey: key });
      const prev = queryClient.getQueryData<ReconciliationResult[]>(key);
      queryClient.setQueryData<ReconciliationResult[]>(
        key,
        (old) => old?.filter((item) => item.id !== vars.id) ?? []
      );
      return { prev, key };
    },
    onError: (_err, _vars, ctx) => {
      if (ctx?.key) queryClient.setQueryData(ctx.key, ctx.prev);
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["reconciliation"] }),
  });
}

export function useImportStatement() {
  return useMutation({
    mutationFn: async (vars: { file: File; bank_code: BankCode; onProgress?: (p: number) => void }) => {
      const ingest = await reconciliationService.import(vars.file, vars.bank_code, vars.onProgress);
      const today = new Date();
      const weekAgo = new Date(today.getTime() - 7 * 86_400_000);
      await reconciliationService.run({
        bank_code: vars.bank_code,
        from_date: weekAgo.toISOString().slice(0, 10),
        to_date: today.toISOString().slice(0, 10),
      });
      return ingest;
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["reconciliation"] }),
  });
}
