"use client";

import Link from "next/link";
import { ColumnDef } from "@tanstack/react-table";
import { FileWarning, Send, Clock3, CheckCircle2 } from "lucide-react";

import DataTable from "../../../components/ui/DataTable";
import StatusBadge from "../../../components/shared/StatusBadge";
import AmountDisplay from "../../../components/shared/AmountDisplay";
import { Button } from "../../../components/ui/Button";
import { Panel, PanelHead, PanelTag, PanelTitle } from "../../../components/ui/Panel";

type STRStatus = "DRAFT" | "SUBMITTED" | "ACKNOWLEDGED" | "OVERDUE";

interface STRReportRow {
  id: string;
  transaction_id: string;
  merchant: string;
  amount: number;
  currency: string;
  report_date: string;
  submitted_by: string;
  status: STRStatus;
}

const REPORTS: STRReportRow[] = [
  { id: "str-001", transaction_id: "TXN-9f2a1c", merchant: "Merchant A", amount: 490_000, currency: "VND", report_date: "2026-05-09", submitted_by: "demo@psp.vn", status: "DRAFT" },
  { id: "str-002", transaction_id: "TXN-3b8e2d", merchant: "Merchant B", amount: 2_400_000_000, currency: "VND", report_date: "2026-05-08", submitted_by: "compliance@psp.vn", status: "SUBMITTED" },
  { id: "str-003", transaction_id: "TXN-7a0f4e", merchant: "Merchant C", amount: 84_000, currency: "USD", report_date: "2026-05-07", submitted_by: "cfo@psp.vn", status: "ACKNOWLEDGED" },
  { id: "str-004", transaction_id: "TXN-2c5d9b", merchant: "Merchant D", amount: 880_000_000, currency: "VND", report_date: "2026-05-01", submitted_by: "demo@psp.vn", status: "OVERDUE" },
];

export default function ExecutiveStrReports() {
  const total = REPORTS.length;
  const draft = REPORTS.filter((r) => r.status === "DRAFT").length;
  const submitted = REPORTS.filter((r) => r.status === "SUBMITTED").length;
  const overdue = REPORTS.filter((r) => r.status === "OVERDUE").length;

  const columns: ColumnDef<STRReportRow>[] = [
    { accessorKey: "id", header: "Report" },
    { accessorKey: "transaction_id", header: "Txn" },
    { accessorKey: "merchant", header: "Merchant" },
    { accessorKey: "amount", header: "Amount", cell: ({ row }) => <AmountDisplay amount={row.original.amount} currency={row.original.currency} /> },
    { accessorKey: "report_date", header: "Date" },
    { accessorKey: "status", header: "Status", cell: ({ row }) => <StatusBadge status={row.original.status} type="risk" theme="dark" /> },
    {
      id: "actions",
      header: "Actions",
      cell: ({ row }) => (
        <div className="inline-flex items-center gap-1.5">
          <Link href={`/executive/str-reports/${row.original.id}`} className="text-cfo-blue text-[10px] hover:underline">Chi tiết</Link>
          {row.original.status === "DRAFT" && <Button theme="dark" size="sm" variant="primary">Submit</Button>}
        </div>
      ),
    },
  ];

  return (
    <>
      <div className="px-5 pt-4 pb-3 border-b border-cfo-border">
        <div className="font-display text-[16px] font-medium text-cfo-text0">STR Reports</div>
        <div className="text-[11px] text-cfo-text2 mt-0.5">Suspicious transaction report queue · print-ready detail</div>
      </div>
      <div className="p-5 grid gap-3">
        <div className="grid grid-cols-4 gap-3">
          <Metric icon={<FileWarning size={15} />} label="Total" value={total} tone="blue" />
          <Metric icon={<Clock3 size={15} />} label="Draft" value={draft} tone="amber" />
          <Metric icon={<Send size={15} />} label="Submitted" value={submitted} tone="green" />
          <Metric icon={<FileWarning size={15} />} label="Quá hạn" value={overdue} tone="red" />
        </div>
        <Panel theme="dark">
          <PanelHead theme="dark">
            <PanelTitle theme="dark">STR queue</PanelTitle>
            <PanelTag variant="ai">COMPLIANCE</PanelTag>
          </PanelHead>
          <DataTable theme="dark" columns={columns} data={REPORTS} />
        </Panel>
      </div>
    </>
  );
}

function Metric({ icon, label, value, tone }: { icon: React.ReactNode; label: string; value: number; tone: "blue" | "amber" | "green" | "red" }) {
  const toneMap = {
    blue: "bg-cfo-blue-dim border-cfo-blue text-cfo-blue",
    amber: "bg-cfo-amber-dim border-cfo-amber text-cfo-amber",
    green: "bg-cfo-green-dim border-cfo-green text-cfo-green",
    red: "bg-cfo-red-dim border-cfo-red text-cfo-red",
  };
  return (
    <div className={`border rounded px-3.5 py-3 ${toneMap[tone]}`}>
      <div className="flex items-center gap-2 text-[10px] opacity-90">{icon}{label}</div>
      <div className="text-[22px] font-medium tabular-nums mt-1">{value}</div>
    </div>
  );
}
