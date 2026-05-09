"use client";

import { Check, Dot, RefreshCw, Upload, X, AlertCircle } from "lucide-react";
import { useCallback, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";

import ManualMatchDrawer from "../../../components/finance/ManualMatchDrawer";
import { PartialMatchModal } from "../../../components/finance/PartialMatchModal";
import { Chip } from "../../../components/ui/Chip";
import { Button } from "../../../components/ui/Button";
import {
  arService,
  apService,
  reconciliationService,
  type Invoice,
  type Bill,
} from "../../../lib/services";
import {
  useImportStatement,
  useReconciliationItems,
  type MatchStatus,
  type ReconciliationItem,
} from "../../../hooks/useReconciliation";
import { formatVND, formatUSD } from "../../../lib/formatters";
import { cn } from "../../../lib/cn";
import type { Transaction } from "../../../hooks/useManualMatch";

type ReconTabStatus = "UNMATCHED" | "PARTIAL" | "MATCHED";

const TABS: Array<{ key: ReconTabStatus; label: string; tone: "danger" | "warn" | "ok" }> = [
  { key: "UNMATCHED", label: "Unmatched", tone: "danger" },
  { key: "PARTIAL", label: "Partial", tone: "warn" },
  { key: "MATCHED", label: "Completed", tone: "ok" },
];

export default function FinanceReconciliationPage() {
  const [active, setActive] = useState<ReconTabStatus>("UNMATCHED");
  const [bankFilter, setBankFilter] = useState<string>("ALL");
  const [search, setSearch] = useState("");
  const [partialItem, setPartialItem] = useState<ReconciliationItem | null>(null);
  const [manualItem, setManualItem] = useState<ReconciliationItem | null>(null);

  const { data: items = [], isLoading } = useReconciliationItems(active);
  const { data: allCounts } = useQuery({
    queryKey: ["reconciliation", "ALL"],
    queryFn: () => reconciliationService.listResults({}),
  });

  const counts = useMemo(() => {
    const buckets: Record<ReconTabStatus, number> = { MATCHED: 0, PARTIAL: 0, UNMATCHED: 0 };
    for (const it of allCounts ?? []) {
      if (it.match_type === "MATCHED") buckets.MATCHED++;
      else if (it.match_type === "PARTIAL") buckets.PARTIAL++;
      else if (it.match_type === "UNMATCHED") buckets.UNMATCHED++;
    }
    return buckets;
  }, [allCounts]);
  const matchRate =
    (counts.MATCHED + counts.PARTIAL + counts.UNMATCHED) > 0
      ? (counts.MATCHED * 100) / (counts.MATCHED + counts.PARTIAL + counts.UNMATCHED)
      : 0;

  const filtered = useMemo(() => {
    return items.filter((it) => {
      if (bankFilter !== "ALL" && it.bank && it.bank !== bankFilter) return false;
      if (search) {
        const q = search.toLowerCase();
        const blob = `${it.txn_ref ?? ""} ${it.bank ?? ""} ${it.description ?? ""}`.toLowerCase();
        if (!blob.includes(q)) return false;
      }
      return true;
    });
  }, [items, bankFilter, search]);

  const handleRowClick = useCallback((item: ReconciliationItem) => {
    if (item.match_type === "PARTIAL") setPartialItem(item);
    else if (item.match_type === "UNMATCHED") setManualItem(item);
  }, []);

  return (
    <>
      {/* page-head */}
      <div className="px-5 pt-3.5 pb-2.5 bg-fin-bg1 border-b border-fin-border flex items-center gap-2.5 flex-shrink-0">
        <div>
          <div className="font-display text-[15px] font-medium text-fin-text0">
            Reconciliation Worklist
          </div>
          <div className="text-[10px] text-fin-text2 mt-0.5">
            VCB · CTB · Binance · Auto-run 06:00 ICT
          </div>
        </div>
        <div className="ml-auto flex gap-1.5">
          <RunNowButton />
          <ImportButton />
        </div>
      </div>

      <div className="px-5 py-3.5 flex-1 flex flex-col gap-3">
        {/* summary 3 cards */}
        <div className="grid grid-cols-3 gap-2.5">
          <SumCard
            tone="g"
            icon={<Check size={16} />}
            value={counts.MATCHED}
            label={`Matched · ${matchRate.toFixed(1)}% rate`}
            valueClass="text-fin-green-dk"
          />
          <SumCard
            tone="a"
            icon={<Dot size={16} />}
            value={counts.PARTIAL}
            label="Partial · ±0.5% tolerance"
            valueClass="text-fin-amber"
          />
          <SumCard
            tone="r"
            icon={<X size={16} />}
            value={counts.UNMATCHED}
            label="Unmatched · manual queue"
            valueClass="text-fin-red-md"
          />
        </div>

        {/* main panel */}
        <div className="bg-fin-bg1 border border-fin-border rounded overflow-hidden">
          {/* tabs */}
          <div className="flex border-b border-fin-border">
            {TABS.map((tab) => {
              const isActive = active === tab.key;
              const count = counts[tab.key];
              const countCls =
                tab.tone === "warn"
                  ? "bg-fin-amber-bg text-fin-amber"
                  : tab.tone === "ok"
                    ? "bg-fin-green-bg text-fin-green-dk"
                    : "bg-fin-red-bg text-fin-red-dk";
              return (
                <button
                  key={tab.key}
                  onClick={() => setActive(tab.key)}
                  className={cn(
                    "px-3.5 py-2 text-[10px] cursor-pointer border-b-2 -mb-px transition-all tracking-wide flex items-center gap-1.5",
                    isActive
                      ? "text-fin-green-dk border-fin-green-md"
                      : "text-fin-text2 border-transparent hover:text-fin-text1"
                  )}
                >
                  {tab.label}
                  <span className={cn("text-[9px] px-1.5 py-[1px] rounded-sm", countCls)}>{count}</span>
                </button>
              );
            })}
          </div>

          {/* toolbar */}
          <div className="px-3.5 py-2 border-b border-fin-border flex items-center gap-2">
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Tìm txn_ref, ngân hàng..."
              className="bg-fin-bg0 border border-fin-border rounded-sm px-2.5 py-1 font-mono text-[11px] text-fin-text0 w-[200px] focus:outline-none focus:border-fin-green-md"
            />
            <select
              value={bankFilter}
              onChange={(e) => setBankFilter(e.target.value)}
              className="bg-fin-bg0 border border-fin-border rounded-sm px-2 py-1 font-mono text-[10px] text-fin-text1"
            >
              <option value="ALL">Tất cả ngân hàng</option>
              <option value="VCB">VCB</option>
              <option value="CTB">CTB</option>
              <option value="BINANCE">Binance</option>
            </select>
            <select className="bg-fin-bg0 border border-fin-border rounded-sm px-2 py-1 font-mono text-[10px] text-fin-text1">
              <option>Tất cả ngày</option>
              <option>Hôm nay</option>
              <option>7 ngày</option>
            </select>
            <span className="ml-auto text-[10px] text-fin-text2">
              {filtered.length} items · Chọn để xử lý hàng loạt
            </span>
          </div>

          {/* table */}
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-[11px]">
              <thead>
                <tr className="bg-fin-bg0">
                  <th className="tbl-head w-7 text-fin-text2">
                    <input type="checkbox" className="w-3.5 h-3.5" />
                  </th>
                  <th className="tbl-head text-fin-text2">TXN REF</th>
                  <th className="tbl-head text-fin-text2">NGÀY</th>
                  <th className="tbl-head text-fin-text2">SỐ TIỀN</th>
                  <th className="tbl-head text-fin-text2">TIỀN TỆ</th>
                  <th className="tbl-head text-fin-text2">NGÂN HÀNG</th>
                  <th className="tbl-head text-fin-text2">MÔ TẢ</th>
                  <th className="tbl-head text-fin-text2">TRẠNG THÁI</th>
                  <th className="tbl-head text-fin-text2">THAO TÁC</th>
                </tr>
              </thead>
              <tbody>
                {isLoading && (
                  <tr>
                    <td colSpan={9} className="tbl-cell text-center text-fin-text2 py-6">
                      Đang tải...
                    </td>
                  </tr>
                )}
                {!isLoading && filtered.length === 0 && (
                  <tr>
                    <td colSpan={9} className="tbl-cell text-center text-fin-text2 py-6">
                      Không có dòng nào
                    </td>
                  </tr>
                )}
                {filtered.map((item) => (
                  <tr
                    key={item.id}
                    className="border-b border-fin-border hover:bg-fin-bg0 cursor-pointer"
                    onClick={() => handleRowClick(item)}
                  >
                    <td className="tbl-cell" onClick={(e) => e.stopPropagation()}>
                      <input type="checkbox" className="w-3.5 h-3.5" />
                    </td>
                    <td className="tbl-cell text-fin-text0 font-medium">
                      {item.txn_ref ?? item.transaction_id?.slice(0, 10) ?? item.id.slice(0, 10)}
                    </td>
                    <td className="tbl-cell text-fin-text1">{item.date ?? "-"}</td>
                    <td className="tbl-cell text-fin-text1 tabular-nums">
                      {item.amount != null
                        ? item.currency === "USD"
                          ? formatUSD(item.amount)
                          : formatVND(item.amount)
                        : "-"}
                    </td>
                    <td className="tbl-cell text-fin-text1">{item.currency ?? "VND"}</td>
                    <td className="tbl-cell text-fin-text1">{item.bank ?? "-"}</td>
                    <td className="tbl-cell text-fin-text2 max-w-[160px] truncate">
                      {item.description ?? "—"}
                    </td>
                    <td className="tbl-cell">
                      <Chip
                        variant={
                          item.match_type === "MATCHED"
                            ? "matched"
                            : item.match_type === "PARTIAL"
                              ? "partial"
                              : "unmatched"
                        }
                      >
                        {item.match_type}
                      </Chip>
                    </td>
                    <td className="tbl-cell" onClick={(e) => e.stopPropagation()}>
                      <RowAction item={item} onPartial={setPartialItem} onManual={setManualItem} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* pag */}
          <div className="flex items-center gap-1.5 px-3.5 py-2 border-t border-fin-border text-[10px] text-fin-text2">
            Hiển thị {filtered.length} / {items.length} ·
            <button className="px-2 py-0.5 border border-fin-green-md bg-fin-green-bg text-fin-green-dk rounded-sm font-mono text-[10px]">
              1
            </button>
          </div>
        </div>

        {/* AR / AP grid */}
        <ARAPGrid />

        {/* import bank statement panel */}
        <ImportPanel />
      </div>

      {partialItem && <PartialMatchModal item={partialItem} onClose={() => setPartialItem(null)} />}
      {manualItem && (
        <ManualMatchDrawer
          transaction={toManualTransaction(manualItem)}
          open
          onClose={() => setManualItem(null)}
          onMatch={() => setManualItem(null)}
        />
      )}
    </>
  );
}

function toManualTransaction(item: ReconciliationItem): Transaction {
  return {
    id: item.id,
    transaction_id: item.transaction_id ?? undefined,
    txn_ref: item.txn_ref,
    txn_date: item.date,
    date: item.date,
    amount: item.amount,
    currency: item.currency,
    counterparty_bank: item.bank,
    status: item.match_type,
    match_type: item.match_type,
    statement_id: item.statement_id ?? null,
  };
}

function SumCard({
  tone,
  icon,
  value,
  label,
  valueClass,
}: {
  tone: "g" | "a" | "r";
  icon: React.ReactNode;
  value: number | string;
  label: string;
  valueClass: string;
}) {
  const iconCls =
    tone === "g"
      ? "bg-fin-green-bg text-fin-green-md"
      : tone === "a"
        ? "bg-fin-amber-bg text-fin-amber"
        : "bg-fin-red-bg text-fin-red-md";
  return (
    <div className="bg-fin-bg1 border border-fin-border rounded px-3.5 py-3 flex items-center gap-3">
      <div
        className={cn(
          "w-8 h-8 rounded flex items-center justify-center flex-shrink-0",
          iconCls
        )}
      >
        {icon}
      </div>
      <div>
        <div className={cn("text-[18px] font-medium tabular-nums leading-none", valueClass)}>
          {value}
        </div>
        <div className="text-[10px] text-fin-text2 mt-0.5">{label}</div>
      </div>
    </div>
  );
}

function RowAction({
  item,
  onPartial,
  onManual,
}: {
  item: ReconciliationItem;
  onPartial: (i: ReconciliationItem) => void;
  onManual: (i: ReconciliationItem) => void;
}) {
  if (item.match_type === "PARTIAL") {
    return (
      <Button variant="primary" size="sm" onClick={() => onPartial(item)}>
        Xử lý
      </Button>
    );
  }
  if (item.match_type === "UNMATCHED") {
    return (
      <Button variant="ghost" size="sm" onClick={() => onManual(item)}>
        Khớp thủ công
      </Button>
    );
  }
  return <span className="text-fin-text3 text-[10px]">—</span>;
}

function RunNowButton() {
  const [busy, setBusy] = useState(false);
  return (
    <Button
      variant="secondary"
      onClick={async () => {
        setBusy(true);
        try {
          const today = new Date();
          const weekAgo = new Date(today.getTime() - 7 * 86_400_000);
          await reconciliationService.run({
            bank_code: "VCB",
            from_date: weekAgo.toISOString().slice(0, 10),
            to_date: today.toISOString().slice(0, 10),
          });
        } finally {
          setBusy(false);
        }
      }}
      disabled={busy}
    >
      <RefreshCw size={11} />
      {busy ? "Đang chạy..." : "Run now"}
    </Button>
  );
}

function ImportButton() {
  return (
    <Button
      variant="import"
      onClick={() => document.getElementById("statement-dropzone")?.scrollIntoView({ behavior: "smooth" })}
    >
      <Upload size={11} />
      Import CSV
    </Button>
  );
}

function ARAPGrid() {
  const { data: invoices = [] } = useQuery({
    queryKey: ["ar", "invoices"],
    queryFn: () => arService.listInvoices(0, 4),
  });
  const { data: bills = [] } = useQuery({
    queryKey: ["ap", "bills"],
    queryFn: () => apService.listBills(0, 4),
  });

  const totalOutstanding = invoices.reduce((sum, inv) => sum + Number(inv.amount ?? 0), 0);
  const totalOverdue = invoices
    .filter((i) => i.status === "OVERDUE")
    .reduce((sum, inv) => sum + Number(inv.amount ?? 0), 0);
  const totalPayable = bills.reduce((sum, b) => sum + Number(b.amount ?? 0), 0);
  const pendingAP = bills
    .filter((b) => b.status === "PENDING")
    .reduce((sum, b) => sum + Number(b.amount ?? 0), 0);

  return (
    <div className="grid grid-cols-2 gap-3">
      {/* AR */}
      <div className="bg-fin-bg1 border border-fin-border rounded overflow-hidden">
        <div className="px-3.5 py-2.5 border-b border-fin-border flex items-center gap-2">
          <span className="text-[11px] font-medium text-fin-text0">AR — Invoices</span>
          <span className="text-[9px] text-fin-text2">phải thu từ merchant</span>
          <Button variant="primary" size="sm" className="ml-auto">
            + Tạo
          </Button>
        </div>
        <div className="overflow-x-auto">
          <ArTable invoices={invoices} />
        </div>
        <div className="px-3.5 py-2 border-t border-fin-border flex gap-4 text-[10px]">
          <span className="text-fin-text2">
            Tổng outstanding: <strong className="text-fin-text0">{formatVND(totalOutstanding)}</strong>
          </span>
          <span className="text-fin-red-md">Overdue: {formatVND(totalOverdue)}</span>
        </div>
      </div>
      {/* AP */}
      <div className="bg-fin-bg1 border border-fin-border rounded overflow-hidden">
        <div className="px-3.5 py-2.5 border-b border-fin-border flex items-center gap-2">
          <span className="text-[11px] font-medium text-fin-text0">AP — Bills</span>
          <span className="text-[9px] text-fin-text2">phải trả ngân hàng / mạng lưới</span>
          <Button variant="secondary" size="sm" className="ml-auto">
            + Nhập bill
          </Button>
        </div>
        <div className="overflow-x-auto">
          <ApTable bills={bills} />
        </div>
        <div className="px-3.5 py-2 border-t border-fin-border flex gap-4 text-[10px]">
          <span className="text-fin-text2">
            Tổng phải trả: <strong className="text-fin-text0">{formatVND(totalPayable)}</strong>
          </span>
          <span className="text-fin-amber">Pending approval: {formatVND(pendingAP)}</span>
        </div>
      </div>
    </div>
  );
}

function ArTable({ invoices }: { invoices: Invoice[] }) {
  return (
    <table className="w-full border-collapse text-[11px]">
      <thead>
        <tr className="bg-fin-bg0">
          <th className="tbl-head text-fin-text2">INV REF</th>
          <th className="tbl-head text-fin-text2">MERCHANT</th>
          <th className="tbl-head text-fin-text2">SỐ TIỀN</th>
          <th className="tbl-head text-fin-text2">ĐÁO HẠN</th>
          <th className="tbl-head text-fin-text2">STATUS</th>
          <th className="tbl-head text-fin-text2"></th>
        </tr>
      </thead>
      <tbody>
        {invoices.length === 0 && (
          <tr>
            <td colSpan={6} className="tbl-cell text-center text-fin-text2 py-3">
              Không có invoice
            </td>
          </tr>
        )}
        {invoices.map((inv) => (
          <tr key={inv.id} className="border-b border-fin-border last:border-b-0 hover:bg-fin-bg0">
            <td className="tbl-cell text-fin-text0 font-medium">{inv.invoice_ref}</td>
            <td className="tbl-cell text-fin-text1">{inv.merchant_name ?? inv.customer_name ?? "—"}</td>
            <td className="tbl-cell text-fin-text1 tabular-nums">{formatVND(inv.amount)}</td>
            <td className={cn("tbl-cell", inv.status === "OVERDUE" ? "text-fin-red-md" : "text-fin-text1")}>
              {inv.due_date}
              {inv.status === "OVERDUE" && " ⚠"}
            </td>
            <td className="tbl-cell">
              <Chip
                variant={
                  inv.status === "PAID"
                    ? "paid"
                    : inv.status === "OVERDUE"
                      ? "overdue"
                      : inv.status === "PARTIAL"
                        ? "partial"
                        : inv.status === "SENT"
                          ? "sent"
                          : "draft"
                }
              >
                {inv.status}
              </Chip>
            </td>
            <td className="tbl-cell">
              <Button variant={inv.status === "OVERDUE" || inv.status === "SENT" ? "primary" : "secondary"} size="sm">
                {inv.status === "DRAFT" ? "Gửi" : inv.status === "PARTIAL" ? "Nhắc nợ" : "Thu tiền"}
              </Button>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function ApTable({ bills }: { bills: Bill[] }) {
  return (
    <table className="w-full border-collapse text-[11px]">
      <thead>
        <tr className="bg-fin-bg0">
          <th className="tbl-head text-fin-text2">BILL REF</th>
          <th className="tbl-head text-fin-text2">VENDOR</th>
          <th className="tbl-head text-fin-text2">SỐ TIỀN</th>
          <th className="tbl-head text-fin-text2">STATUS</th>
          <th className="tbl-head text-fin-text2">THAO TÁC</th>
        </tr>
      </thead>
      <tbody>
        {bills.length === 0 && (
          <tr>
            <td colSpan={5} className="tbl-cell text-center text-fin-text2 py-3">
              Không có bill
            </td>
          </tr>
        )}
        {bills.map((b) => (
          <tr key={b.id} className="border-b border-fin-border last:border-b-0 hover:bg-fin-bg0">
            <td className="tbl-cell text-fin-text0 font-medium">{b.bill_ref}</td>
            <td className="tbl-cell text-fin-text1">{b.vendor_name ?? "—"}</td>
            <td className="tbl-cell text-fin-text1 tabular-nums">
              {b.currency === "USD" ? formatUSD(b.amount) : formatVND(b.amount)}
            </td>
            <td className="tbl-cell">
              <Chip
                variant={
                  b.status === "PAID"
                    ? "paid"
                    : b.status === "APPROVED"
                      ? "approved"
                      : b.status === "REJECTED"
                        ? "unmatched"
                        : "pending"
                }
              >
                {b.status}
              </Chip>
            </td>
            <td className="tbl-cell">
              {b.status === "PENDING" ? (
                <span className="inline-flex gap-1">
                  <Button variant="primary" size="sm">Duyệt</Button>
                  <Button variant="danger" size="sm">Từ chối</Button>
                </span>
              ) : b.status === "APPROVED" ? (
                <Button variant="import" size="sm">Thanh toán</Button>
              ) : (
                <span className="text-[10px] text-fin-text3">Xem bút toán</span>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function ImportPanel() {
  const [bank, setBank] = useState<"VCB" | "CTB" | "BINANCE">("VCB");
  const [progress, setProgress] = useState(0);
  const importMut = useImportStatement();

  const onFile = (file: File | undefined) => {
    if (!file) return;
    setProgress(0);
    importMut.mutate({ file, bank_code: bank, onProgress: setProgress });
  };

  return (
    <div className="bg-fin-bg1 border border-fin-border rounded overflow-hidden" id="statement-dropzone">
      <div className="px-3.5 py-2.5 border-b border-fin-border flex items-center gap-2">
        <span className="text-[11px] font-medium text-fin-text0">Import bank statement</span>
        <span className="text-[10px] text-fin-text2">CSV · UTF-8 hoặc Windows-1252 · Auto-detect encoding</span>
        <select
          value={bank}
          onChange={(e) => setBank(e.target.value as "VCB" | "CTB" | "BINANCE")}
          className="ml-auto bg-fin-bg0 border border-fin-border rounded-sm px-2 py-1 font-mono text-[10px] text-fin-text1"
        >
          <option value="VCB">VCB</option>
          <option value="CTB">CTB</option>
          <option value="BINANCE">BINANCE</option>
        </select>
      </div>
      <label className="block border-2 border-dashed border-fin-border2 rounded m-3.5 p-5 text-center cursor-pointer hover:border-fin-green-md hover:bg-fin-green-bg transition-all">
        <Upload size={24} className="text-fin-text3 mx-auto mb-1.5" />
        <div className="text-[11px] text-fin-text2">Kéo thả file CSV hoặc click để chọn</div>
        <div className="text-[10px] text-fin-text3 mt-0.5">
          Hỗ trợ: VCB · Citibank · Binance export · Max 50MB
        </div>
        <input
          type="file"
          accept=".csv"
          className="hidden"
          onChange={(e) => onFile(e.target.files?.[0])}
        />
      </label>
      {importMut.isPending && (
        <div className="px-3.5 pb-2 text-[10px] text-fin-text2 flex items-center gap-2">
          <AlertCircle size={11} />
          Đang upload {progress}%...
        </div>
      )}
      <div className="px-3.5 pb-3 grid grid-cols-3 gap-2.5 text-[10px]">
        <ImportStatBox bank="VCB" lastTime="15/01 06:12 · 320 dòng" status="✓ 308 khớp · 12 partial" tone="ok" />
        <ImportStatBox bank="CTB" lastTime="14/01 18:44 · 87 dòng" status="✓ 82 khớp · 5 partial" tone="ok" />
        <ImportStatBox bank="Binance" lastTime="14/01 23:00 · 142 dòng" status="⚠ 7 unmatched · cần xử lý" tone="warn" />
      </div>
    </div>
  );
}

function ImportStatBox({
  bank,
  lastTime,
  status,
  tone,
}: {
  bank: string;
  lastTime: string;
  status: string;
  tone: "ok" | "warn";
}) {
  return (
    <div className="bg-fin-bg0 rounded-sm p-2 border border-fin-border">
      <div className="text-fin-text2 mb-0.5">Lần import cuối · {bank}</div>
      <div className="text-fin-text0 font-medium">{lastTime}</div>
      <div className={cn("mt-0.5", tone === "ok" ? "text-fin-green-md" : "text-fin-amber")}>{status}</div>
    </div>
  );
}
