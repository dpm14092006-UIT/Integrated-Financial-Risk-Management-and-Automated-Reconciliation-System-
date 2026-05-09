"use client";

import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, Clock, FileText, List, Lock, Plus, Scale, ShieldAlert } from "lucide-react";

import DataTable from "../../../components/ui/DataTable";
import AmountDisplay from "../../../components/shared/AmountDisplay";
import { Button } from "../../../components/ui/Button";
import { Chip } from "../../../components/ui/Chip";
import { Panel, PanelHead, PanelTitle } from "../../../components/ui/Panel";
import { PostJournalModal } from "../../../components/finance/PostJournalModal";
import { ApprovalWorklist } from "../../../components/finance/ApprovalWorklist";
import { FiscalPeriodPanel } from "../../../components/finance/FiscalPeriodPanel";
import { BlacklistPanel } from "../../../components/finance/BlacklistPanel";
import { ledgerService, type TrialBalanceRow, type StatementRow } from "../../../lib/services";
import { formatDate, formatVND } from "../../../lib/formatters";
import { cn } from "../../../lib/cn";

type Tab = "trial-balance" | "approval" | "fiscal-periods" | "blacklist";

const FALLBACK_ROWS: TrialBalanceRow[] = [
  { code: "1111", name: "Tiền mặt", account_type: "ASSET", total_debit: 12_000_000_000, total_credit: 1_000_000_000, net_balance: 11_000_000_000 },
  { code: "1121", name: "VCB VND", account_type: "ASSET", total_debit: 540_000_000_000, total_credit: 210_000_000_000, net_balance: 330_000_000_000 },
  { code: "1122", name: "Citibank USD", account_type: "ASSET", total_debit: 96_000_000_000, total_credit: 34_000_000_000, net_balance: 62_000_000_000 },
  { code: "131", name: "Merchant Receivable", account_type: "ASSET", total_debit: 82_000_000_000, total_credit: 51_000_000_000, net_balance: 31_000_000_000 },
  { code: "331", name: "Merchant Payable", account_type: "LIABILITY", total_debit: 20_000_000_000, total_credit: 57_500_000_000, net_balance: -37_500_000_000 },
  { code: "511", name: "Transaction Fee Revenue", account_type: "REVENUE", total_debit: 0, total_credit: 19_400_000_000, net_balance: -19_400_000_000 },
  { code: "611", name: "Acquiring Bank Fee", account_type: "EXPENSE", total_debit: 8_600_000_000, total_credit: 0, net_balance: 8_600_000_000 },
];

export default function FinanceDashboard() {
  const [activeTab, setActiveTab] = useState<Tab>("trial-balance");
  const [asOf, setAsOf] = useState(new Date().toISOString().slice(0, 10));
  const [currency, setCurrency] = useState("VND");
  const [expanded, setExpanded] = useState<Record<string, boolean>>({ ASSET: true, LIABILITY: true, REVENUE: true, EXPENSE: true, EQUITY: true });
  const [journalOpen, setJournalOpen] = useState(false);
  const [statementAccount, setStatementAccount] = useState<TrialBalanceRow | null>(null);

  const { data } = useQuery({
    queryKey: ["trial-balance", asOf, currency],
    queryFn: () => ledgerService.getTrialBalance(asOf, currency),
    retry: 1,
  });

  const rows = data?.rows?.length ? data.rows : FALLBACK_ROWS;
  const totals = useMemo(() => {
    const assets = rows.filter((r) => r.account_type === "ASSET").reduce((sum, r) => sum + Math.max(0, r.net_balance), 0);
    const liabilities = rows.filter((r) => r.account_type === "LIABILITY").reduce((sum, r) => sum + Math.abs(r.net_balance), 0);
    const equity = rows.filter((r) => r.account_type === "EQUITY").reduce((sum, r) => sum + Math.abs(r.net_balance), 0);
    const debit = data?.total_debit ?? rows.reduce((sum, r) => sum + r.total_debit, 0);
    const credit = data?.total_credit ?? rows.reduce((sum, r) => sum + r.total_credit, 0);
    return { assets, liabilities, equity, balanced: Math.abs(debit - credit) < 0.01, debit, credit };
  }, [rows, data]);

  const grouped = ["ASSET", "LIABILITY", "EQUITY", "REVENUE", "EXPENSE"].map((type) => ({
    type,
    rows: rows.filter((row) => row.account_type === type),
  }));

  const TABS: { id: Tab; label: string; icon: React.ReactNode }[] = [
    { id: "trial-balance",   label: "Trial Balance",     icon: <Scale size={12} /> },
    { id: "approval",        label: "Approval Worklist", icon: <Clock size={12} /> },
    { id: "fiscal-periods",  label: "Fiscal Periods",    icon: <Lock size={12} /> },
    { id: "blacklist",       label: "Blacklist",         icon: <ShieldAlert size={12} /> },
  ];

  return (
    <>
      {/* Top bar */}
      <div className="px-5 pt-3.5 pb-0 bg-fin-bg1 border-b border-fin-border">
        <div className="flex items-center gap-3 pb-2.5">
          <div>
            <div className="font-display text-[15px] font-medium text-fin-text0">Finance Control</div>
            <div className="text-[10px] text-fin-text2 mt-0.5">Double-entry ledger · Approval · Fiscal periods · Compliance</div>
          </div>
          <div className="ml-auto flex items-center gap-2">
            {activeTab === "trial-balance" && (
              <>
                <input type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} className="journal-input w-auto" />
                <select value={currency} onChange={(e) => setCurrency(e.target.value)} className="journal-input w-auto">
                  <option>VND</option>
                  <option>USD</option>
                  <option>USDT</option>
                </select>
              </>
            )}
            <Button variant="primary" onClick={() => setJournalOpen(true)}><Plus size={12} /> Tạo bút toán</Button>
          </div>
        </div>

        {/* Tab bar */}
        <div className="flex gap-0">
          {TABS.map((tab) => (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              className={cn(
                "flex items-center gap-1.5 px-3.5 py-2 text-[11px] border-b-2 transition-colors",
                activeTab === tab.id
                  ? "border-fin-accent text-fin-text0 font-medium"
                  : "border-transparent text-fin-text2 hover:text-fin-text1"
              )}
            >
              {tab.icon}
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      {/* Tab content */}
      <div className="p-5">
        {activeTab === "trial-balance" && (
          <div className="grid gap-3">
            <div className="grid grid-cols-4 gap-3">
              <Metric label="Tổng tài sản" value={formatVND(totals.assets)} tone="green" />
              <Metric label="Tổng nợ" value={formatVND(totals.liabilities)} tone="red" />
              <Metric label="Vốn / equity" value={formatVND(totals.equity)} tone="blue" />
              <Metric label="Trạng thái cân bằng" value={totals.balanced ? "Balanced" : "Unbalanced"} tone={totals.balanced ? "green" : "red"} />
            </div>

            <Panel>
              <PanelHead>
                <Scale size={14} className="text-fin-green-md" />
                <PanelTitle>Account type grouping</PanelTitle>
                <div className="ml-auto text-[10px] text-fin-text2">DR {formatVND(totals.debit)} · CR {formatVND(totals.credit)}</div>
              </PanelHead>
              <div>
                {grouped.map((group) => (
                  <div key={group.type} className="border-b last:border-b-0 border-fin-border">
                    <button
                      className="w-full px-3.5 py-2 bg-fin-bg0 flex items-center gap-2 text-left"
                      onClick={() => setExpanded((current) => ({ ...current, [group.type]: !current[group.type] }))}
                    >
                      {expanded[group.type] ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
                      <span className="text-[10px] uppercase tracking-widest2 text-fin-text2">{group.type}</span>
                      <span className="ml-auto text-[10px] text-fin-text3">{group.rows.length} accounts</span>
                    </button>
                    {expanded[group.type] && (
                      <table className="w-full text-[11px]">
                        <tbody>
                          {group.rows.map((row) => (
                            <tr key={row.code} onClick={() => setStatementAccount(row)} className="border-t border-fin-border hover:bg-fin-bg0 cursor-pointer h-[34px]">
                              <td className="tbl-cell w-[80px] font-medium text-fin-green-dk">{row.code}</td>
                              <td className="tbl-cell text-fin-text0">
                                {["1121", "1122", "1123", "131", "331"].includes(row.code) && <Chip variant="sent" className="mr-2">PSP</Chip>}
                                {row.name}
                              </td>
                              <td className="tbl-cell text-right tabular-nums text-fin-text1"><AmountDisplay amount={row.total_debit} currency={currency} /></td>
                              <td className="tbl-cell text-right tabular-nums text-fin-text1"><AmountDisplay amount={row.total_credit} currency={currency} /></td>
                              <td className={cn("tbl-cell text-right tabular-nums font-medium", row.net_balance < 0 ? "text-fin-red-md" : "text-fin-green-dk")}>
                                <AmountDisplay amount={row.net_balance} currency={currency} />
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    )}
                  </div>
                ))}
              </div>
            </Panel>
          </div>
        )}

        {activeTab === "approval" && (
          <Panel>
            <PanelHead>
              <Clock size={14} className="text-amber-400" />
              <PanelTitle>Approval Worklist</PanelTitle>
              <div className="ml-auto text-[10px] text-fin-text2">Bút toán chờ duyệt — maker-checker enforced</div>
            </PanelHead>
            <div className="p-4">
              <ApprovalWorklist />
            </div>
          </Panel>
        )}

        {activeTab === "fiscal-periods" && (
          <Panel>
            <PanelHead>
              <Lock size={14} className="text-fin-text2" />
              <PanelTitle>Fiscal Period Management</PanelTitle>
              <div className="ml-auto text-[10px] text-fin-text2">Lock kỳ kế toán để chặn journal entry retroactive</div>
            </PanelHead>
            <div className="p-4">
              <FiscalPeriodPanel />
            </div>
          </Panel>
        )}

        {activeTab === "blacklist" && (
          <Panel>
            <PanelHead>
              <ShieldAlert size={14} className="text-fin-red-dk" />
              <PanelTitle>Blacklist &amp; Sanctions</PanelTitle>
              <div className="ml-auto text-[10px] text-fin-text2">OFAC · UN Sanctions · SBV Watchlist · Internal Blacklist</div>
            </PanelHead>
            <div className="p-4">
              <BlacklistPanel />
            </div>
          </Panel>
        )}
      </div>

      <PostJournalModal open={journalOpen} onClose={() => setJournalOpen(false)} />
      {statementAccount && <AccountStatementPanel account={statementAccount} onClose={() => setStatementAccount(null)} />}
    </>
  );
}

function AccountStatementPanel({ account, onClose }: { account: TrialBalanceRow; onClose: () => void }) {
  const today = new Date().toISOString().slice(0, 10);
  const fromDate = `${today.slice(0, 8)}01`;
  const { data } = useQuery({
    queryKey: ["account-statement", account.code, fromDate, today],
    queryFn: () => ledgerService.getAccountStatement(account.code, fromDate, today),
    retry: 1,
  });
  const rows: StatementRow[] = data?.rows?.length ? data.rows : [
    { entry_date: today, reference: "JE-001", description: "Payment received", debit: 50_000_000, credit: 0, running_balance: account.net_balance },
    { entry_date: today, reference: "JE-002", description: "Bank fee", debit: 0, credit: 650_000, running_balance: account.net_balance - 650_000 },
  ];

  return (
    <div className="fixed inset-0 z-40 bg-black/30" onClick={onClose}>
      <aside className="absolute right-0 top-0 h-full w-[min(720px,94vw)] bg-fin-bg1 border-l border-fin-border shadow-xl grid grid-rows-[52px_1fr]" onClick={(e) => e.stopPropagation()}>
        <header className="px-5 border-b border-fin-border flex items-center gap-2">
          <FileText size={14} className="text-fin-green-md" />
          <div>
            <div className="font-display text-[14px] text-fin-text0">{account.code} · {account.name}</div>
            <div className="text-[10px] text-fin-text2">Opening balance {formatVND(account.net_balance)}</div>
          </div>
          <Button className="ml-auto" variant="secondary" onClick={onClose}>Đóng</Button>
        </header>
        <div className="p-4 overflow-y-auto">
          <div className="mb-3 bg-fin-green-bg border border-fin-green-md/30 rounded px-3 py-2 text-[11px] text-fin-green-dk">
            Running balance được tính lũy kế theo từng bút toán, màu đỏ khi âm.
          </div>
          <DataTable
            data={rows}
            enableSearch={false}
            enableColumnVisibility={false}
            columns={[
              { accessorKey: "entry_date", header: "Date", cell: ({ row }) => formatDate(row.original.entry_date) },
              { accessorKey: "reference", header: "Ref" },
              { accessorKey: "description", header: "Description" },
              { accessorKey: "debit", header: "DR", cell: ({ row }) => <AmountDisplay amount={row.original.debit} /> },
              { accessorKey: "credit", header: "CR", cell: ({ row }) => <AmountDisplay amount={row.original.credit} /> },
              { accessorKey: "running_balance", header: "Running", cell: ({ row }) => <span className={row.original.running_balance < 0 ? "text-fin-red-md" : "text-fin-green-dk"}><AmountDisplay amount={row.original.running_balance} /></span> },
            ]}
          />
        </div>
      </aside>
    </div>
  );
}

function Metric({ label, value, tone }: { label: string; value: string; tone: "green" | "red" | "blue" }) {
  const toneClass = tone === "green" ? "border-fin-green-md bg-fin-green-bg text-fin-green-dk" : tone === "red" ? "border-fin-red-md bg-fin-red-bg text-fin-red-dk" : "border-fin-blue-md bg-fin-blue-bg text-fin-blue-dk";
  return (
    <div className={`border rounded px-3.5 py-3 ${toneClass}`}>
      <div className="text-[10px] opacity-80">{label}</div>
      <div className="text-[18px] font-medium tabular-nums mt-1">{value}</div>
    </div>
  );
}
