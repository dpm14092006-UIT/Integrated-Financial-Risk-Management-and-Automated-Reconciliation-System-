"use client";

import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import axios from "axios";
import { Banknote, Database, Landmark, Search, ShieldAlert } from "lucide-react";
import { useSearchParams } from "next/navigation";

import { Button } from "../../../components/ui/Button";
import { Panel, PanelHead, PanelTitle } from "../../../components/ui/Panel";

type Summary = {
  loaded: boolean;
  dataset: string;
  accounts_count: number;
  transactions_count: number;
  laundering_count: number;
  operational_transactions: number;
  reconciliation_rows: number;
  banks_count: number;
  entities_count: number;
  total_amount_paid: number;
  imported_at?: string;
  top_banks: { bank_name: string; txn_count: number; amount_paid: number; laundering_count: number }[];
  risk_buckets: { risk_level: string; txn_count: number }[];
};

type AccountRow = {
  bank_name: string;
  bank_id: number;
  account_number: string;
  entity_id: string;
  entity_name: string;
};

type TransactionRow = {
  txn_ref: string;
  txn_timestamp: string;
  from_bank_name?: string;
  from_account: string;
  from_entity_name?: string;
  to_bank_name?: string;
  to_account: string;
  to_entity_name?: string;
  amount_paid: number;
  payment_currency: string;
  amount_received: number;
  receiving_currency: string;
  payment_format: string;
  channel: string;
  currency_code: string;
  is_laundering: number;
};

type PageResponse<T> = {
  total: number;
  limit: number;
  offset: number;
  items: T[];
};

const nf = new Intl.NumberFormat("en-US");
const money = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });

type Section = "transactions" | "accounts" | "fixed-assets" | "fx" | "users";

export default function FinanceMasterData() {
  const searchParams = useSearchParams();
  const routeTab = searchParams.get("tab");
  const section: Section =
    routeTab === "accounts" || routeTab === "fixed-assets" || routeTab === "fx" || routeTab === "users"
      ? routeTab
      : "transactions";

  const [tableTab, setTableTab] = useState<"transactions" | "accounts">(section === "accounts" ? "accounts" : "transactions");
  const [query, setQuery] = useState("");
  const [launderingOnly, setLaunderingOnly] = useState(false);

  const summary = useQuery({
    queryKey: ["ibm-summary"],
    queryFn: async () => (await axios.get<Summary>("/api/v1/ibm/summary")).data,
  });

  const accounts = useQuery({
    queryKey: ["ibm-accounts", query],
    queryFn: async () =>
      (
        await axios.get<PageResponse<AccountRow>>("/api/v1/ibm/accounts", {
          params: { limit: 80, search: query || undefined },
        })
      ).data,
    enabled: section === "accounts" || tableTab === "accounts",
  });

  const transactions = useQuery({
    queryKey: ["ibm-transactions", query, launderingOnly],
    queryFn: async () =>
      (
        await axios.get<PageResponse<TransactionRow>>("/api/v1/ibm/transactions", {
          params: { limit: 80, search: query || undefined, laundering: launderingOnly ? true : undefined },
        })
      ).data,
    enabled: section === "transactions" || tableTab === "transactions",
  });

  const s = summary.data;
  const matchRate = useMemo(() => {
    if (!s?.operational_transactions) return "0.0";
    const matched = (s.risk_buckets ?? []).reduce((sum, row) => sum + (row.risk_level === "LOW" ? row.txn_count : 0), 0);
    return ((matched / s.operational_transactions) * 100).toFixed(1);
  }, [s]);

  const titleMap: Record<Section, string> = {
    transactions: "IBM AML HI-Small Database",
    accounts: "Cây tài khoản",
    "fixed-assets": "Tài sản cố định",
    fx: "Tỉ giá FX",
    users: "Người dùng và RBAC",
  };

  const subtitleMap: Record<Section, string> = {
    transactions: "Accounts và transactions đã combine trong DuckDB và cấp dữ liệu cho reconciliation.",
    accounts: "Danh mục account, entity và bank đang dùng trong operational projection.",
    "fixed-assets": "Route TSCĐ đã tách riêng. Branch hiện tại chưa có module TSCĐ chi tiết.",
    fx: "Route FX đã tách riêng. Branch hiện tại chưa có bảng FX rates và revaluation UI.",
    users: "Route RBAC đã tách riêng. Branch hiện tại chưa có user management UI chi tiết.",
  };

  const showPlaceholder = section === "fixed-assets" || section === "fx" || section === "users";

  return (
    <>
      <div className="px-5 pt-3.5 pb-2.5 bg-fin-bg1 border-b border-fin-border">
        <div className="flex items-center gap-3">
          <div>
            <div className="font-display text-[15px] font-medium text-fin-text0">{titleMap[section]}</div>
            <div className="text-[10px] text-fin-text2 mt-0.5">{subtitleMap[section]}</div>
          </div>
          <div className="ml-auto flex items-center gap-2">
            <div className="relative">
              <Search size={12} className="absolute left-2 top-1/2 -translate-y-1/2 text-fin-text2" />
              <input
                className="h-8 w-[280px] rounded border border-fin-border bg-fin-bg0 pl-7 pr-2 text-[11px] text-fin-text0 outline-none"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Tìm account, entity, txn ref..."
              />
            </div>
            <Button
              variant={launderingOnly ? "danger" : "secondary"}
              onClick={() => setLaunderingOnly((v) => !v)}
              disabled={showPlaceholder || tableTab !== "transactions"}
            >
              <ShieldAlert size={12} /> Laundering
            </Button>
          </div>
        </div>
      </div>

      <div className="p-5 flex flex-col gap-3 overflow-auto">
        <div className="grid grid-cols-5 gap-3">
          <Metric icon={<Database size={14} />} label="Transactions raw" value={nf.format(s?.transactions_count ?? 0)} />
          <Metric icon={<Landmark size={14} />} label="Accounts raw" value={nf.format(s?.accounts_count ?? 0)} />
          <Metric icon={<ShieldAlert size={14} />} label="Laundering labels" value={nf.format(s?.laundering_count ?? 0)} tone="red" />
          <Metric icon={<Banknote size={14} />} label="Operational txns" value={nf.format(s?.operational_transactions ?? 0)} tone="blue" />
          <Metric icon={<Database size={14} />} label="Recon rows" value={nf.format(s?.reconciliation_rows ?? 0)} sub={`${matchRate}% low-risk projection`} />
        </div>

        <div className="grid grid-cols-[1.2fr_1fr] gap-3">
          <Panel>
            <PanelHead>
              <PanelTitle>Top banks by transaction volume</PanelTitle>
              <span className="ml-auto text-[10px] text-fin-text2">
                {nf.format(s?.banks_count ?? 0)} banks · {nf.format(s?.entities_count ?? 0)} entities
              </span>
            </PanelHead>
            <div className="overflow-x-auto">
              <table className="w-full text-[11px]">
                <thead className="bg-fin-bg0 text-fin-text2">
                  <tr>
                    <th className="px-3 py-2 text-left font-medium">Bank</th>
                    <th className="px-3 py-2 text-right font-medium">Transactions</th>
                    <th className="px-3 py-2 text-right font-medium">Amount paid</th>
                    <th className="px-3 py-2 text-right font-medium">Laundering</th>
                  </tr>
                </thead>
                <tbody>
                  {(s?.top_banks ?? []).map((bank) => (
                    <tr key={bank.bank_name} className="border-t border-fin-border">
                      <td className="px-3 py-2 text-fin-text0">{bank.bank_name}</td>
                      <td className="px-3 py-2 text-right tabular-nums text-fin-text1">{nf.format(bank.txn_count)}</td>
                      <td className="px-3 py-2 text-right tabular-nums text-fin-text1">{money.format(bank.amount_paid)}</td>
                      <td className="px-3 py-2 text-right tabular-nums text-fin-red-dk">{nf.format(bank.laundering_count)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>

          <Panel>
            <PanelHead>
              <PanelTitle>Risk buckets in operational projection</PanelTitle>
            </PanelHead>
            <div className="p-3 flex flex-col gap-2">
              {(s?.risk_buckets ?? []).map((bucket) => (
                <Bucket key={bucket.risk_level} label={bucket.risk_level} value={bucket.txn_count} total={s?.operational_transactions ?? 1} />
              ))}
              <div className="mt-1 text-[10px] text-fin-text2">
                Imported at: {s?.imported_at ? new Date(s.imported_at).toLocaleString("vi-VN") : "not loaded"}
              </div>
            </div>
          </Panel>
        </div>

        <Panel>
          <PanelHead>
            <div className="flex gap-1">
              <Button size="sm" variant={tableTab === "transactions" ? "primary" : "ghost"} onClick={() => setTableTab("transactions")}>
                Transactions
              </Button>
              <Button size="sm" variant={tableTab === "accounts" ? "primary" : "ghost"} onClick={() => setTableTab("accounts")}>
                Accounts
              </Button>
            </div>
            <span className="ml-auto text-[10px] text-fin-text2">
              {tableTab === "accounts"
                ? `${nf.format(accounts.data?.total ?? 0)} account rows`
                : `${nf.format(transactions.data?.total ?? 0)} combined rows`}
            </span>
          </PanelHead>
          {showPlaceholder ? (
            <EmptyState section={section} />
          ) : tableTab === "accounts" || section === "accounts" ? (
            <AccountsTable loading={accounts.isLoading} rows={accounts.data?.items ?? []} />
          ) : (
            <TransactionsTable loading={transactions.isLoading} rows={transactions.data?.items ?? []} />
          )}
        </Panel>
      </div>
    </>
  );
}

function Metric({
  icon,
  label,
  value,
  sub,
  tone = "green",
}: {
  icon: React.ReactNode;
  label: string;
  value: string;
  sub?: string;
  tone?: "green" | "red" | "blue";
}) {
  const toneMap = {
    green: "border-fin-green-md bg-fin-green-bg text-fin-green-dk",
    red: "border-fin-red-md bg-fin-red-bg text-fin-red-dk",
    blue: "border-fin-blue-md bg-fin-blue-bg text-fin-blue-dk",
  };
  return (
    <div className={`rounded border px-3.5 py-3 ${toneMap[tone]}`}>
      <div className="flex items-center gap-2 text-[10px] uppercase tracking-wide opacity-80">{icon}{label}</div>
      <div className="mt-1 text-[20px] font-medium tabular-nums">{value}</div>
      <div className="mt-0.5 min-h-[14px] text-[10px] opacity-75">{sub ?? ""}</div>
    </div>
  );
}

function Bucket({ label, value, total }: { label: string; value: number; total: number }) {
  const pct = Math.min(100, Math.round((value / Math.max(total, 1)) * 100));
  const color =
    label === "CRITICAL" ? "bg-fin-red-md" : label === "HIGH" ? "bg-fin-blue-md" : label === "MEDIUM" ? "bg-fin-green-md" : "bg-fin-green-dk";
  return (
    <div>
      <div className="mb-1 flex justify-between text-[10px] text-fin-text1">
        <span>{label}</span>
        <span className="tabular-nums">{nf.format(value)} · {pct}%</span>
      </div>
      <div className="h-2 rounded bg-fin-bg2">
        <div className={`h-2 rounded ${color}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

function EmptyState({ section }: { section: Section }) {
  const bodyMap: Record<Section, string> = {
    transactions: "",
    accounts: "",
    "fixed-assets": "Module tài sản cố định chưa có page chi tiết trong snapshot này. Điều hướng đã được phân tách đúng, không còn rơi về Master data generic.",
    fx: "Module FX chưa có page chi tiết trong snapshot này. Điều hướng đã được phân tách đúng, không còn rơi về Master data generic.",
    users: "Module RBAC chưa có page chi tiết trong snapshot này. Điều hướng đã được phân tách đúng, không còn rơi về Master data generic.",
  };
  return (
    <div className="px-4 py-8">
      <div className="text-[13px] font-medium text-fin-text0">{section}</div>
      <div className="mt-2 max-w-[720px] text-[11px] text-fin-text2">{bodyMap[section]}</div>
    </div>
  );
}

function TransactionsTable({ rows, loading }: { rows: TransactionRow[]; loading: boolean }) {
  return (
    <div className="overflow-auto max-h-[520px]">
      <table className="w-full min-w-[1180px] text-[10.5px]">
        <thead className="sticky top-0 bg-fin-bg0 text-fin-text2">
          <tr>
            <th className="px-3 py-2 text-left font-medium">Txn ref</th>
            <th className="px-3 py-2 text-left font-medium">Timestamp</th>
            <th className="px-3 py-2 text-left font-medium">Sender</th>
            <th className="px-3 py-2 text-left font-medium">Receiver</th>
            <th className="px-3 py-2 text-right font-medium">Paid</th>
            <th className="px-3 py-2 text-right font-medium">Received</th>
            <th className="px-3 py-2 text-left font-medium">Format</th>
            <th className="px-3 py-2 text-left font-medium">Channel</th>
            <th className="px-3 py-2 text-left font-medium">Label</th>
          </tr>
        </thead>
        <tbody>
          {loading && <EmptyRow text="Đang tải transactions..." colSpan={9} />}
          {!loading && rows.length === 0 && <EmptyRow text="Không có transactions" colSpan={9} />}
          {rows.map((row) => (
            <tr key={row.txn_ref} className="border-t border-fin-border hover:bg-fin-bg0">
              <td className="px-3 py-2 font-mono text-fin-blue-dk">{row.txn_ref}</td>
              <td className="px-3 py-2 text-fin-text2">{new Date(row.txn_timestamp).toLocaleString("vi-VN")}</td>
              <td className="px-3 py-2 text-fin-text1">
                <div className="font-medium text-fin-text0">{row.from_account}</div>
                <div className="truncate max-w-[220px] text-fin-text2">{row.from_entity_name ?? row.from_bank_name ?? "Unknown"}</div>
              </td>
              <td className="px-3 py-2 text-fin-text1">
                <div className="font-medium text-fin-text0">{row.to_account}</div>
                <div className="truncate max-w-[220px] text-fin-text2">{row.to_entity_name ?? row.to_bank_name ?? "Unknown"}</div>
              </td>
              <td className="px-3 py-2 text-right tabular-nums text-fin-text0">{money.format(row.amount_paid)} {row.payment_currency}</td>
              <td className="px-3 py-2 text-right tabular-nums text-fin-text1">{money.format(row.amount_received)} {row.receiving_currency}</td>
              <td className="px-3 py-2 text-fin-text1">{row.payment_format}</td>
              <td className="px-3 py-2"><span className="rounded bg-fin-bg2 px-1.5 py-0.5 text-[9px] text-fin-text1">{row.channel}</span></td>
              <td className="px-3 py-2">
                {row.is_laundering ? (
                  <span className="rounded bg-fin-red-bg px-1.5 py-0.5 text-[9px] text-fin-red-dk">LAUNDERING</span>
                ) : (
                  <span className="rounded bg-fin-green-bg px-1.5 py-0.5 text-[9px] text-fin-green-dk">LEGIT</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function AccountsTable({ rows, loading }: { rows: AccountRow[]; loading: boolean }) {
  return (
    <div className="overflow-auto max-h-[520px]">
      <table className="w-full text-[10.5px]">
        <thead className="sticky top-0 bg-fin-bg0 text-fin-text2">
          <tr>
            <th className="px-3 py-2 text-left font-medium">Bank</th>
            <th className="px-3 py-2 text-left font-medium">Bank ID</th>
            <th className="px-3 py-2 text-left font-medium">Account number</th>
            <th className="px-3 py-2 text-left font-medium">Entity ID</th>
            <th className="px-3 py-2 text-left font-medium">Entity name</th>
          </tr>
        </thead>
        <tbody>
          {loading && <EmptyRow text="Đang tải accounts..." colSpan={5} />}
          {!loading && rows.length === 0 && <EmptyRow text="Không có accounts" colSpan={5} />}
          {rows.map((row) => (
            <tr key={`${row.bank_id}-${row.account_number}`} className="border-t border-fin-border hover:bg-fin-bg0">
              <td className="px-3 py-2 text-fin-text0">{row.bank_name}</td>
              <td className="px-3 py-2 font-mono text-fin-text2">{row.bank_id}</td>
              <td className="px-3 py-2 font-mono text-fin-blue-dk">{row.account_number}</td>
              <td className="px-3 py-2 font-mono text-fin-text2">{row.entity_id}</td>
              <td className="px-3 py-2 text-fin-text1">{row.entity_name}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function EmptyRow({ text, colSpan }: { text: string; colSpan: number }) {
  return (
    <tr>
      <td colSpan={colSpan} className="px-3 py-8 text-center text-[11px] text-fin-text2">
        {text}
      </td>
    </tr>
  );
}
