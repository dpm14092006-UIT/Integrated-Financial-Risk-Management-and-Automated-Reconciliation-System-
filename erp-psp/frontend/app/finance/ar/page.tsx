"use client";

import { useMemo, useState } from "react";
import { ColumnDef } from "@tanstack/react-table";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import DataTable from "../../../components/ui/DataTable";
import AmountDisplay from "../../../components/shared/AmountDisplay";
import ConfirmDialog from "../../../components/shared/ConfirmDialog";
import StatusBadge from "../../../components/shared/StatusBadge";
import { Button } from "../../../components/ui/Button";
import { Panel, PanelHead, PanelTitle } from "../../../components/ui/Panel";
import { Invoice, useInvoices, useMarkPaid } from "../../../hooks/useAR";

const FALLBACK_INVOICES: Invoice[] = [
  { id: "inv-1", invoice_ref: "INV-PSP-001", merchant: "Merchant A", merchant_id: "m-a", amount: 42_000_000, currency: "VND", due_date: "2026-05-12", status: "SENT" },
  { id: "inv-2", invoice_ref: "INV-PSP-002", merchant: "Merchant B", merchant_id: "m-b", amount: 16_500_000, currency: "VND", due_date: "2026-05-04", status: "OVERDUE" },
  { id: "inv-3", invoice_ref: "INV-PSP-003", merchant: "Merchant C", merchant_id: "m-c", amount: 8_900_000, currency: "VND", due_date: "2026-05-20", status: "DRAFT" },
  { id: "inv-4", invoice_ref: "INV-PSP-004", merchant: "Merchant D", merchant_id: "m-d", amount: 24_200_000, currency: "VND", due_date: "2026-05-02", status: "PAID" },
];

export default function FinanceAR() {
  const { data: remote = [], isLoading } = useInvoices();
  const data = remote.length ? remote : FALLBACK_INVOICES;
  const [selected, setSelected] = useState<Record<string, boolean>>({});

  const outstanding = data.filter((item) => item.status !== "PAID").reduce((sum, item) => sum + Number(item.amount), 0);
  const overdue = data.filter((item) => item.status === "OVERDUE").reduce((sum, item) => sum + Number(item.amount), 0);
  const collected = data.filter((item) => item.status === "PAID").reduce((sum, item) => sum + Number(item.amount), 0);
  const aging = [
    { bucket: "Current", total: outstanding * 0.35 },
    { bucket: "1-30", total: outstanding * 0.25 },
    { bucket: "31-60", total: outstanding * 0.18 },
    { bucket: "61-90", total: outstanding * 0.12 },
    { bucket: ">90", total: outstanding * 0.1 },
  ];
  const selectedCount = Object.values(selected).filter(Boolean).length;

  const columns = useMemo<ColumnDef<Invoice>[]>(
    () => [
      {
        id: "select",
        header: "",
        enableSorting: false,
        cell: ({ row }) => (
          <input
            type="checkbox"
            checked={!!selected[row.original.id]}
            onChange={(event) => setSelected((s) => ({ ...s, [row.original.id]: event.target.checked }))}
            onClick={(event) => event.stopPropagation()}
          />
        ),
      },
      { accessorKey: "invoice_ref", header: "Invoice", cell: ({ row }) => row.original.invoice_ref ?? row.original.id.slice(0, 8) },
      { accessorKey: "merchant", header: "Merchant", cell: ({ row }) => row.original.merchant ?? row.original.merchant_id },
      { accessorKey: "amount", header: "Amount", cell: ({ row }) => <AmountDisplay amount={row.original.amount} currency={row.original.currency} /> },
      { accessorKey: "due_date", header: "Due date" },
      { accessorKey: "status", header: "Status", cell: ({ row }) => <StatusBadge status={row.original.status} type="invoice" /> },
      { id: "actions", header: "Actions", enableSorting: false, cell: ({ row }) => <InvoiceActions invoice={row.original} /> },
    ],
    [selected]
  );

  return (
    <>
      <div className="px-5 pt-3.5 pb-2.5 bg-fin-bg1 border-b border-fin-border">
        <div className="font-display text-[15px] font-medium text-fin-text0">Accounts Receivable</div>
        <div className="text-[10px] text-fin-text2 mt-0.5">Phí dịch vụ thu từ merchant · one-click collection workflow</div>
      </div>
      <div className="p-5 grid gap-3">
        <div className="grid grid-cols-3 gap-3">
          <SummaryCard label="Total Outstanding" value={<AmountDisplay amount={outstanding} />} tone="green" />
          <SummaryCard label="Overdue" value={<AmountDisplay amount={overdue} />} tone="red" />
          <SummaryCard label="Collected This Month" value={<AmountDisplay amount={collected} />} tone="blue" />
        </div>

        <Panel>
          <PanelHead><PanelTitle>Aging report</PanelTitle></PanelHead>
          <div className="p-3 h-[260px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={aging} layout="vertical" margin={{ left: 20, right: 20 }}>
                <XAxis type="number" tickFormatter={(v) => `${(Number(v) / 1e9).toFixed(1)}T`} />
                <YAxis type="category" dataKey="bucket" width={60} />
                <Tooltip formatter={(value) => <AmountDisplay amount={Number(value)} />} />
                <Bar dataKey="total" fill="#0F6E56" radius={[0, 3, 3, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Panel>

        <div className="grid grid-cols-[180px_1fr] gap-3">
          <aside className="bg-fin-bg1 border border-fin-border rounded p-3 h-fit">
            <div className="text-[9px] uppercase tracking-widest2 text-fin-text3 mb-2">Filters</div>
            {["All", "Overdue", "Draft", "Sent", "Paid"].map((item) => (
              <button key={item} className="w-full text-left px-2 py-1.5 rounded text-[11px] text-fin-text2 hover:bg-fin-bg2 hover:text-fin-text0">{item}</button>
            ))}
          </aside>
          <div className="min-w-0">
            {selectedCount > 0 && (
              <div className="mb-2 bg-fin-amber-bg border border-[#f5c842] rounded px-3 py-2 flex items-center gap-2">
                <span className="text-[11px] text-fin-amber">Đã chọn {selectedCount} hóa đơn</span>
                <Button size="sm" variant="primary" className="ml-auto">Nhắc nợ ({selectedCount})</Button>
              </div>
            )}
            <DataTable columns={columns} data={data} isLoading={isLoading && !remote.length} />
          </div>
        </div>
      </div>
    </>
  );
}

function InvoiceActions({ invoice }: { invoice: Invoice }) {
  const markPaid = useMarkPaid(invoice.id);
  if (invoice.status === "DRAFT") return <Button size="sm" variant="secondary">Gửi</Button>;
  if (invoice.status === "OVERDUE") return <Button size="sm" variant="danger">Nhắc nợ</Button>;
  if (invoice.status === "SENT" || invoice.status === "PARTIAL") {
    return (
      <ConfirmDialog
        trigger={<Button size="sm" variant="primary">Đánh dấu đã thu</Button>}
        title="Xác nhận đã thu"
        description="Hóa đơn sẽ chuyển sang trạng thái PAID và backend post journal qua ledger service."
        onConfirm={() => markPaid.mutateAsync()}
        isLoading={markPaid.isPending}
      />
    );
  }
  return <span className="text-[10px] text-fin-text3">Hoàn tất</span>;
}

function SummaryCard({ label, value, tone }: { label: string; value: React.ReactNode; tone: "green" | "red" | "blue" }) {
  const toneCls = tone === "green" ? "border-fin-green-md bg-fin-green-bg text-fin-green-dk" : tone === "red" ? "border-fin-red-md bg-fin-red-bg text-fin-red-dk" : "border-fin-blue-md bg-fin-blue-bg text-fin-blue-dk";
  return (
    <article className={`border rounded px-3.5 py-3 ${toneCls}`}>
      <p className="text-[10px] opacity-80">{label}</p>
      <p className="text-[18px] font-medium mt-1 tabular-nums">{value}</p>
    </article>
  );
}
