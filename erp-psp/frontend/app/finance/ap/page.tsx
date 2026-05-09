"use client";

import { useMemo } from "react";
import { ColumnDef } from "@tanstack/react-table";
import { Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import DataTable from "../../../components/ui/DataTable";
import AmountDisplay from "../../../components/shared/AmountDisplay";
import ConfirmDialog from "../../../components/shared/ConfirmDialog";
import StatusBadge from "../../../components/shared/StatusBadge";
import { Button } from "../../../components/ui/Button";
import { Panel, PanelHead, PanelTitle } from "../../../components/ui/Panel";
import { Bill, useApproveBill, useBills, useMarkBillPaid, usePaymentForecast } from "../../../hooks/useAP";

const FALLBACK_BILLS: Bill[] = [
  { id: "bill-1", bill_ref: "VISA-2026-05", vendor_id: "visa", vendor_name: "Visa Network", amount: 72_000_000, currency: "VND", due_date: "2026-05-13", status: "PENDING" },
  { id: "bill-2", bill_ref: "MC-2026-05", vendor_id: "mc", vendor_name: "Mastercard", amount: 64_000_000, currency: "VND", due_date: "2026-05-16", status: "APPROVED" },
  { id: "bill-3", bill_ref: "VCB-MDR-041", vendor_id: "vcb", vendor_name: "Vietcombank", amount: 22_500_000, currency: "VND", due_date: "2026-05-20", status: "PAID" },
];

export default function FinanceAP() {
  const { data: remote = [], isLoading } = useBills();
  const data = remote.length ? remote : FALLBACK_BILLS;
  const forecast = usePaymentForecast(30);
  const forecastItems = forecast.data?.items?.length ? forecast.data.items : Array.from({ length: 12 }, (_, i) => ({ date: `05/${String(i + 10).padStart(2, "0")}`, expected_outflow: 12_000_000 + i * 2_300_000 }));

  const totalPayable = data.filter((item) => item.status !== "PAID").reduce((sum, item) => sum + Number(item.amount), 0);
  const dueThisWeek = data.filter((item) => new Date(item.due_date).getTime() <= Date.now() + 7 * 86400000).reduce((sum, item) => sum + Number(item.amount), 0);
  const paid = data.filter((item) => item.status === "PAID").reduce((sum, item) => sum + Number(item.amount), 0);

  const columns = useMemo<ColumnDef<Bill>[]>(
    () => [
      { accessorKey: "bill_ref", header: "Bill ref" },
      { accessorKey: "vendor_name", header: "Vendor" },
      { accessorKey: "amount", header: "Amount", cell: ({ row }) => <AmountDisplay amount={row.original.amount} currency={row.original.currency} /> },
      { accessorKey: "due_date", header: "Due date" },
      { accessorKey: "status", header: "Status", cell: ({ row }) => <StatusBadge status={row.original.status} type="bill" /> },
      { id: "actions", header: "Actions", enableSorting: false, cell: ({ row }) => <BillActions bill={row.original} /> },
    ],
    []
  );

  return (
    <>
      <div className="px-5 pt-3.5 pb-2.5 bg-fin-bg1 border-b border-fin-border">
        <div className="font-display text-[15px] font-medium text-fin-text0">Accounts Payable</div>
        <div className="text-[10px] text-fin-text2 mt-0.5">Phí trả acquiring bank, card network, MDR và interchange</div>
      </div>
      <div className="p-5 grid gap-3">
        <div className="grid grid-cols-3 gap-3">
          <SummaryCard label="Total Payable" value={<AmountDisplay amount={totalPayable} />} tone="green" />
          <SummaryCard label="Due This Week" value={<AmountDisplay amount={dueThisWeek} />} tone="amber" />
          <SummaryCard label="Paid This Month" value={<AmountDisplay amount={paid} />} tone="blue" />
        </div>

        <Panel>
          <PanelHead><PanelTitle>Payment forecast · 30 ngày tới</PanelTitle></PanelHead>
          <div className="p-3 h-[260px]">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={forecastItems} margin={{ left: 10, right: 20 }}>
                <XAxis dataKey="date" tick={{ fontSize: 10 }} />
                <YAxis tickFormatter={(v) => `${(Number(v) / 1e9).toFixed(1)}T`} tick={{ fontSize: 10 }} />
                <Tooltip formatter={(value) => <AmountDisplay amount={Number(value)} />} />
                <Line type="monotone" dataKey="expected_outflow" stroke="#185FA5" strokeWidth={2} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Panel>

        <DataTable columns={columns} data={data} isLoading={isLoading && !remote.length} />
      </div>
    </>
  );
}

function BillActions({ bill }: { bill: Bill }) {
  const approve = useApproveBill(bill.id);
  const markPaid = useMarkBillPaid(bill.id);
  if (bill.status === "PENDING") {
    return (
      <div className="inline-flex items-center gap-1.5">
        <ConfirmDialog trigger={<Button size="sm" variant="primary">Phê duyệt</Button>} title="Phê duyệt bill" description="Bill sẽ chuyển sang APPROVED." onConfirm={() => approve.mutateAsync()} isLoading={approve.isPending} />
        <Button size="sm" variant="danger">Từ chối</Button>
      </div>
    );
  }
  if (bill.status === "APPROVED") {
    return <ConfirmDialog trigger={<Button size="sm" variant="import">Đánh dấu đã trả</Button>} title="Xác nhận đã trả" description="Bill sẽ được hạch toán thanh toán qua ledger service." onConfirm={() => markPaid.mutateAsync()} isLoading={markPaid.isPending} />;
  }
  if (bill.status === "PAID") return <a href="/finance/dashboard" className="text-[10px] text-fin-blue-md hover:underline">Xem bút toán</a>;
  return null;
}

function SummaryCard({ label, value, tone }: { label: string; value: React.ReactNode; tone: "green" | "amber" | "blue" }) {
  const toneCls = tone === "green" ? "border-fin-green-md bg-fin-green-bg text-fin-green-dk" : tone === "amber" ? "border-[#f5c842] bg-fin-amber-bg text-fin-amber" : "border-fin-blue-md bg-fin-blue-bg text-fin-blue-dk";
  return (
    <article className={`border rounded px-3.5 py-3 ${toneCls}`}>
      <p className="text-[10px] opacity-80">{label}</p>
      <p className="text-[18px] font-medium mt-1 tabular-nums">{value}</p>
    </article>
  );
}
