"use client";

import { useMutation, useQuery } from "@tanstack/react-query";

import { apService, queryClient } from "../lib/services";

export interface Bill {
  id: string;
  bill_ref: string;
  vendor_id: string;
  vendor_name: string;
  amount: number;
  currency: string;
  due_date: string;
  category?: string;
  status: "PENDING" | "APPROVED" | "PAID" | "VOID";
}

export interface ForecastDay {
  date: string;
  expected_outflow: number;
}

export function useBills(filters?: Record<string, string>) {
  return useQuery({
    queryKey: ["bills", filters],
    queryFn: async () => apService.listBills(Number(filters?.offset ?? 0), Number(filters?.limit ?? 100)) as Promise<Bill[]>,
  });
}

export function usePaymentForecast(days = 30) {
  return useQuery({
    queryKey: ["payment-forecast", days],
    queryFn: async () => {
      const response = await apService.getForecast(days);
      return {
        days: response.days,
        items: (response as unknown as { items?: ForecastDay[] }).items ?? response.buckets?.map((b) => ({ date: b.date, expected_outflow: b.amount })) ?? [],
      };
    },
  });
}

export function useApproveBill(billId?: string) {
  return useMutation({
    mutationFn: async () => {
      if (!billId) throw new Error("billId is required");
      return apService.approve(billId);
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["bills"] }),
  });
}

export function useMarkBillPaid(billId?: string) {
  return useMutation({
    mutationFn: async () => {
      if (!billId) throw new Error("billId is required");
      return apService.markPaid(billId);
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["bills"] }),
  });
}
