"use client";

import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, FileText } from "lucide-react";

import DataTable from "../../../../../components/ui/DataTable";
import AmountDisplay from "../../../../../components/shared/AmountDisplay";
import { Button } from "../../../../../components/ui/Button";
import { Panel, PanelHead, PanelTitle } from "../../../../../components/ui/Panel";
import { ledgerService, type StatementRow } from "../../../../../lib/services";
import { formatDate, formatVND } from "../../../../../lib/formatters";

const ACCOUNT_LABELS: Record<string, string> = {
  "1111": "Tiền mặt",
  "1121": "VCB VND",
  "1122": "Citibank USD",
  "1123": "Binance USDT",
  "131": "Merchant Receivable",
  "331": "Merchant Payable",
  "511": "Transaction Fee Revenue",
  "611": "Acquiring Bank Fee",
  "642": "Compliance Cost",
};

export default function AccountStatementPage({ params }: { params: { id: string } }) {
  const today = new Date().toISOString().slice(0, 10);
  const [fromDate, setFromDate] = useState(`${today.slice(0, 8)}01`);
  const [toDate, setToDate] = useState(today);
  const [journalDetail, setJournalDetail] = useState<StatementRow | null>(null);

  const { data, isLoading } = useQuery({
    queryKey: ["account-statement", params.id, fromDate, toDate],
    queryFn: () => ledgerService.getAccountStatement(params.id, fromDate, toDate),
    retry: 1,
  });

  const fallbackRows: StatementRow[] = [
    { entry_date: today, reference: "JE-VCB-001", description: "Merchant payment received", debit: 125_000_000, credit: 0, running_balance: 125_000_000 },
    { entry_date: today, reference: "JE-FEE-002", description: "Acquiring bank fee", debit: 0, credit: 1_250_000, running_balance: 123_750_000 },
    { entry_date: today, reference: "JE-SET-003", description: "Settlement payout", debit: 0, credit: 64_000_000, running_balance: 59_750_000 },
  ];
  const rows = data?.rows?.length ? data.rows : fallbackRows;
  const opening = rows.length ? rows[0].running_balance - rows[0].debit + rows[0].credit : 0;

  return (
    <>
      <div className="px-5 pt-3.5 pb-2.5 bg-fin-bg1 border-b border-fin-border flex items-center gap-3">
        <Link href="/finance/dashboard" className="text-fin-text2 hover:text-fin-text0"><ArrowLeft size={16} /></Link>
        <div>
          <div className="font-display text-[15px] font-medium text-fin-text0">Account Statement</div>
          <div className="text-[10px] text-fin-text2 mt-0.5">
            Finance / Trial balance / {params.id} · {ACCOUNT_LABELS[params.id] ?? "Account"}
          </div>
        </div>
        <div className="ml-auto flex gap-2">
          <input type="date" value={fromDate} onChange={(e) => setFromDate(e.target.value)} className="journal-input w-auto" />
          <input type="date" value={toDate} onChange={(e) => setToDate(e.target.value)} className="journal-input w-auto" />
        </div>
      </div>

      <div className="p-5 grid gap-3">
        <div className="grid grid-cols-[260px_1fr] gap-3">
          <div className="bg-fin-green-bg border border-fin-green-md/30 rounded px-4 py-3">
            <div className="text-[10px] text-fin-green-dk/80">Opening balance</div>
            <div className="text-[22px] font-medium text-fin-green-dk tabular-nums mt-1">{formatVND(opening)}</div>
            <div className="text-[10px] text-fin-text2 mt-2">{ACCOUNT_LABELS[params.id] ?? params.id}</div>
          </div>
          <Panel>
            <PanelHead>
              <FileText size={14} className="text-fin-green-md" />
              <PanelTitle>Running balance ledger</PanelTitle>
              <div className="ml-auto text-[10px] text-fin-text2">Click row để xem journal detail</div>
            </PanelHead>
            <DataTable
              columns={[
                { accessorKey: "entry_date", header: "Date", cell: ({ row }) => formatDate(row.original.entry_date) },
                { accessorKey: "reference", header: "Reference" },
                { accessorKey: "description", header: "Description" },
                { accessorKey: "debit", header: "Debit", cell: ({ row }) => <AmountDisplay amount={row.original.debit} /> },
                { accessorKey: "credit", header: "Credit", cell: ({ row }) => <AmountDisplay amount={row.original.credit} /> },
                {
                  accessorKey: "running_balance",
                  header: "Running",
                  cell: ({ row }) => (
                    <span className={row.original.running_balance < 0 ? "text-fin-red-md" : "text-fin-green-dk"}>
                      <AmountDisplay amount={row.original.running_balance} />
                    </span>
                  ),
                },
              ]}
              data={rows}
              isLoading={isLoading && !data}
              onRowClick={setJournalDetail}
              enableColumnVisibility={false}
            />
          </Panel>
        </div>
      </div>

      {journalDetail && (
        <div className="fixed inset-0 z-40 bg-black/30" onClick={() => setJournalDetail(null)}>
          <aside className="absolute right-0 top-0 h-full w-[min(420px,94vw)] bg-fin-bg1 border-l border-fin-border shadow-xl p-5" onClick={(e) => e.stopPropagation()}>
            <div className="font-display text-[14px] text-fin-text0">Journal detail</div>
            <div className="text-[10px] text-fin-text2 mt-1">{journalDetail.reference}</div>
            <div className="mt-4 bg-fin-bg0 border border-fin-border rounded overflow-hidden">
              <Detail label="Ngày" value={formatDate(journalDetail.entry_date)} />
              <Detail label="Mô tả" value={journalDetail.description} />
              <Detail label="Debit" value={<AmountDisplay amount={journalDetail.debit} />} />
              <Detail label="Credit" value={<AmountDisplay amount={journalDetail.credit} />} />
              <Detail label="Running" value={<AmountDisplay amount={journalDetail.running_balance} />} />
            </div>
            <Button className="mt-4" variant="secondary" onClick={() => setJournalDetail(null)}>Đóng</Button>
          </aside>
        </div>
      )}
    </>
  );
}

function Detail({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[110px_1fr] border-b last:border-b-0 border-fin-border">
      <div className="px-3 py-2 bg-fin-bg2 text-[9px] uppercase tracking-widest2 text-fin-text3">{label}</div>
      <div className="px-3 py-2 text-[11px] text-fin-text0">{value}</div>
    </div>
  );
}
