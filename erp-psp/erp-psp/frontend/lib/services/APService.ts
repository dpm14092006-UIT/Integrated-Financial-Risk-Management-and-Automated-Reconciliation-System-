"use client";

import { ApiClient } from "./ApiClient";

export interface Bill {
  id: string;
  bill_ref: string;
  vendor_name?: string;
  amount: number;
  currency: string;
  due_date: string;
  status: "PENDING" | "APPROVED" | "PAID" | "REJECTED";
  created_at?: string;
}

export interface BillCreate {
  bill_ref: string;
  vendor_id: string;
  amount: number;
  currency?: string;
  due_date: string;
  description?: string;
}

export interface PaymentForecast {
  days: number;
  buckets: Array<{ date: string; amount: number; count: number }>;
  total: number;
}

export class APService extends ApiClient {
  listBills(offset = 0, limit = 100): Promise<Bill[]> {
    return this.get<Bill[]>("/api/v1/bills", { params: { offset, limit } });
  }
  createBill(payload: BillCreate): Promise<Bill> {
    return this.post<Bill>("/api/v1/bills", payload);
  }
  approve(id: string): Promise<Bill> {
    return this.patch<Bill>(`/api/v1/bills/${id}/approve`, {});
  }
  markPaid(id: string): Promise<Bill> {
    return this.patch<Bill>(`/api/v1/bills/${id}/mark-paid`, {});
  }
  getForecast(days = 30): Promise<PaymentForecast> {
    return this.get<PaymentForecast>("/api/v1/reports/payment-forecast", { params: { days } });
  }
}
