"use client";

import { useMutation, useQuery } from "@tanstack/react-query";

import { arService, queryClient } from "../lib/services";

export interface Invoice {
  id: string;
  invoice_ref?: string;
  merchant?: string;
  merchant_id: string;
  amount: number;
  currency: string;
  due_date: string;
  status: "DRAFT" | "SENT" | "PARTIAL" | "PAID" | "OVERDUE";
  description?: string;
}

export function useInvoices(filters?: Record<string, string>) {
  return useQuery({
    queryKey: ["invoices", filters],
    queryFn: async () => arService.listInvoices(Number(filters?.offset ?? 0), Number(filters?.limit ?? 100)) as Promise<Invoice[]>,
  });
}

export function useMarkPaid(invoiceId?: string) {
  return useMutation({
    mutationFn: async () => {
      if (!invoiceId) throw new Error("invoiceId is required");
      return arService.markPaid(invoiceId, `PAY-${Date.now()}`);
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["invoices"] }),
  });
}
