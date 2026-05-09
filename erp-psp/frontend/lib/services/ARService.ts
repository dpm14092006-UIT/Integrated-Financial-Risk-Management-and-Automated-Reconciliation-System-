"use client";

import { ApiClient } from "./ApiClient";

export interface Invoice {
  id: string;
  invoice_ref: string;
  merchant_name?: string;
  customer_name?: string;
  amount: number;
  currency: string;
  due_date: string;
  status: "DRAFT" | "SENT" | "PARTIAL" | "PAID" | "OVERDUE";
  created_at?: string;
}

export interface InvoiceCreate {
  invoice_ref: string;
  customer_id: string;
  amount: number;
  currency?: string;
  due_date: string;
  description?: string;
}

export interface AgingReport {
  as_of: string;
  buckets: Array<{ bucket: string; total: number; count: number }>;
  total_outstanding: number;
}

export class ARService extends ApiClient {
  listInvoices(offset = 0, limit = 100): Promise<Invoice[]> {
    return this.get<Invoice[]>("/api/v1/invoices", { params: { offset, limit } });
  }
  getInvoice(id: string): Promise<Invoice> {
    return this.get<Invoice>(`/api/v1/invoices/${id}`);
  }
  createInvoice(payload: InvoiceCreate): Promise<Invoice> {
    return this.post<Invoice>("/api/v1/invoices", payload);
  }
  markPaid(id: string, payment_ref: string): Promise<Invoice> {
    return this.patch<Invoice>(`/api/v1/invoices/${id}/mark-paid`, { payment_ref });
  }
  getAging(as_of: string): Promise<AgingReport> {
    return this.get<AgingReport>("/api/v1/reports/aging", { params: { as_of } });
  }
}
