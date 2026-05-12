"use client";

import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Search, X } from "lucide-react";

import AmountDisplay from "../shared/AmountDisplay";
import StatusBadge from "../shared/StatusBadge";
import { Button } from "../ui/Button";
import { formatDate, formatUSD, formatVND } from "../../lib/formatters";
import { BankStatement, Transaction, useConfirmManualMatch, usePendingStatements } from "../../hooks/useManualMatch";
import { cn } from "../../lib/cn";

const TOLERANCE = Number(process.env.NEXT_PUBLIC_RECON_TOLERANCE ?? "0.005");

interface ManualMatchDrawerProps {
  transaction: Transaction;
  open: boolean;
  onClose: () => void;
  onMatch: (txnId: string, stmtId: string) => void;
}

export default function ManualMatchDrawer({ transaction, open, onClose, onMatch }: ManualMatchDrawerProps) {
  const [selectedStatement, setSelectedStatement] = useState<BankStatement | null>(null);
  const [search, setSearch] = useState("");
  const [bankCode, setBankCode] = useState<"" | "VCB" | "CTB" | "BINANCE">("");
  const confirmMatch = useConfirmManualMatch(onMatch);

  const { data = [], isLoading } = usePendingStatements({
    status: transaction.match_type === "PARTIAL" ? "PARTIAL" : "UNMATCHED",
    bank_code: bankCode || undefined,
  });

  useEffect(() => {
    if (!open) {
      setSelectedStatement(null);
      setSearch("");
      setBankCode("");
    }
  }, [open]);

  if (!open) return null;

  const txnRef = transaction.txn_ref ?? transaction.transaction_id ?? transaction.id;
  const rawDescription = getRawDescription(transaction.raw_payload);
  const filtered = data.filter((statement) => {
    const q = search.trim().toLowerCase();
    if (!q) return true;
    return `${statement.statement_ref} ${statement.description} ${statement.amount}`.toLowerCase().includes(q);
  });
  const diffMeta = selectedStatement ? getDiffMeta(transaction, selectedStatement) : null;

  const submitManualMatch = () => {
    if (!selectedStatement) return;
    confirmMatch.mutate({
      result_id: transaction.id,
      statement_id: selectedStatement.id,
      resolved_by: "finance",
      txn_id: transaction.transaction_id ?? transaction.id,
    });
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/30" onClick={onClose}>
      <aside
        className="absolute right-0 top-0 h-full w-[min(800px,96vw)] bg-fin-bg1 border-l border-fin-border shadow-[-18px_0_45px_rgba(15,23,42,0.16)] grid grid-rows-[52px_1fr_56px]"
        onClick={(event) => event.stopPropagation()}
      >
        <header className="px-5 border-b border-fin-border flex items-center gap-2">
          <div>
            <div className="font-display text-[14px] font-medium text-fin-text0">Khớp thủ công</div>
            <div className="text-[10px] text-fin-text2 mt-0.5">{txnRef}</div>
          </div>
          <button
            onClick={onClose}
            disabled={confirmMatch.isPending}
            className="ml-auto w-7 h-7 border border-fin-border rounded-sm flex items-center justify-center text-fin-text2 hover:bg-fin-bg2"
            aria-label="Đóng"
          >
            <X size={14} />
          </button>
        </header>

        <div className="grid grid-cols-[300px_1fr] min-h-0">
          <section className="border-r border-fin-border p-4 overflow-y-auto">
            <div className="text-[9px] uppercase tracking-widest2 text-fin-text3 mb-2">Transaction detail</div>
            <div className="bg-fin-bg0 border border-fin-border rounded overflow-hidden">
              <DetailRow label="TXN Ref" value={txnRef} strong />
              <DetailRow label="Ngày GD" value={transaction.txn_date || transaction.date ? formatDate(transaction.txn_date ?? transaction.date ?? "") : "-"} />
              <DetailRow label="Số tiền" value={<AmountDisplay amount={transaction.amount ?? 0} currency={transaction.currency} />} strong />
              <DetailRow label="Kênh" value={transaction.channel ?? "-"} />
              <DetailRow label="Ngân hàng đối tác" value={transaction.counterparty_bank ?? "-"} />
              <DetailRow label="Tài khoản đối tác" value={transaction.counterparty_account ?? "-"} />
              <DetailRow label="Trạng thái" value={<StatusBadge status={transaction.status ?? transaction.match_type ?? "UNMATCHED"} type="reconciliation" />} />
            </div>
            <div className="mt-3 bg-fin-blue-bg border border-fin-blue-md/30 rounded px-3 py-2 text-[10px] text-fin-blue-dk leading-relaxed">
              {rawDescription}
            </div>
            {diffMeta && (
              <div className={cn("mt-3 border rounded px-3 py-2 text-[10px]", diffMeta.overTolerance ? "bg-fin-amber-bg border-[#f5c842] text-fin-amber" : "bg-fin-green-bg border-fin-green-md/30 text-fin-green-dk")}>
                <div className="flex items-center gap-1 font-medium mb-1">
                  {diffMeta.overTolerance ? <AlertTriangle size={12} /> : <CheckCircle2 size={12} />}
                  Chênh lệch {formatCurrencyValue(diffMeta.diffAbs, diffMeta.currency)}
                </div>
                {(diffMeta.diffPct * 100).toFixed(2)}% so với internal, tolerance {(TOLERANCE * 100).toFixed(2)}%.
              </div>
            )}
          </section>

          <section className="p-4 min-w-0 overflow-y-auto">
            <div className="flex items-center gap-2 mb-3">
              <div className="relative flex-1">
                <Search size={13} className="absolute left-2 top-1.5 text-fin-text3" />
                <input
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                  placeholder="Tìm số tiền, mã statement, mô tả..."
                  className="w-full pl-7 pr-2 py-1.5 rounded-sm bg-fin-bg0 border border-fin-border text-[11px] outline-none focus:border-fin-green-md"
                />
              </div>
              <select
                value={bankCode}
                onChange={(event) => setBankCode(event.target.value as "" | "VCB" | "CTB" | "BINANCE")}
                className="bg-fin-bg0 border border-fin-border rounded-sm px-2 py-1.5 text-[10px] text-fin-text1"
              >
                <option value="">Tất cả ngân hàng</option>
                <option value="VCB">VCB</option>
                <option value="CTB">CTB</option>
                <option value="BINANCE">Binance</option>
              </select>
            </div>

            <div className="text-[9px] uppercase tracking-widest2 text-fin-text3 mb-2">Bank statements chưa khớp</div>
            <div className="space-y-1.5">
              {isLoading && <div className="text-[11px] text-fin-text2 py-8 text-center">Đang tải statements...</div>}
              {!isLoading && filtered.length === 0 && <div className="text-[11px] text-fin-text2 py-8 text-center">Không tìm thấy statement phù hợp.</div>}
              {!isLoading && filtered.map((statement) => (
                <StatementOption
                  key={statement.id}
                  transaction={transaction}
                  statement={statement}
                  selected={selectedStatement?.id === statement.id}
                  onSelect={setSelectedStatement}
                />
              ))}
            </div>
          </section>
        </div>

        <footer className="px-5 border-t border-fin-border flex items-center gap-2 bg-fin-bg1">
          <div className="text-[10px] text-fin-text2">
            {selectedStatement ? `Đã chọn ${selectedStatement.statement_ref}` : "Chưa chọn statement"}
          </div>
          <div className="ml-auto flex gap-2">
            <Button variant="secondary" onClick={onClose} disabled={confirmMatch.isPending}>Hủy</Button>
            <Button variant="primary" onClick={submitManualMatch} disabled={!selectedStatement || confirmMatch.isPending}>
              {confirmMatch.isPending ? "Đang khớp..." : "Xác nhận khớp"}
            </Button>
          </div>
        </footer>
      </aside>
    </div>
  );
}

function DetailRow({ label, value, strong }: { label: string; value: React.ReactNode; strong?: boolean }) {
  return (
    <div className="grid grid-cols-[110px_1fr] border-b last:border-b-0 border-fin-border">
      <div className="px-3 py-2 text-[9px] uppercase tracking-widest2 text-fin-text3 bg-fin-bg2">{label}</div>
      <div className={cn("px-3 py-2 text-[11px] text-fin-text1 min-w-0 break-words", strong && "font-medium text-fin-text0 tabular-nums")}>{value}</div>
    </div>
  );
}

function StatementOption({
  transaction,
  statement,
  selected,
  onSelect,
}: {
  transaction: Transaction;
  statement: BankStatement;
  selected: boolean;
  onSelect: (statement: BankStatement) => void;
}) {
  const diff = getDiffMeta(transaction, statement);
  return (
    <button
      type="button"
      onClick={() => onSelect(statement)}
      className={cn(
        "w-full text-left border rounded p-2.5 transition-all",
        selected ? "bg-fin-green-bg border-fin-green-md" : "bg-fin-bg0 border-fin-border hover:border-fin-green-md"
      )}
    >
      <div className="flex items-center gap-2">
        <div className="text-[11px] font-medium text-fin-text0">{statement.statement_ref}</div>
        <div className="text-[10px] text-fin-text2">{formatDate(statement.txn_date)}</div>
        <div className="ml-auto text-[11px] tabular-nums text-fin-text0">
          <AmountDisplay amount={statement.amount ?? 0} currency={statement.currency ?? transaction.currency} />
        </div>
      </div>
      <div className="mt-1 flex items-center gap-2 text-[10px]">
        <span className={diff.diff === 0 ? "text-fin-green-dk" : "text-fin-amber"}>
          {diff.diff === 0 ? "Khớp tuyệt đối" : `Lệch ${formatCurrencyValue(diff.diff, diff.currency)}`}
        </span>
        <span className="text-fin-text2 truncate">{statement.description}</span>
      </div>
    </button>
  );
}

function getRawDescription(rawPayload: Transaction["raw_payload"]) {
  if (!rawPayload) return "Không có mô tả raw payload.";
  if (typeof rawPayload === "string") {
    try {
      const parsed = JSON.parse(rawPayload) as { description?: string };
      return parsed.description ?? rawPayload;
    } catch {
      return rawPayload;
    }
  }
  return rawPayload.description ?? "Không có mô tả raw payload.";
}

function getDiffMeta(transaction: Transaction, statement: BankStatement) {
  const baseAmount = Number(transaction.amount ?? 0);
  const diff = Number(statement.amount ?? 0) - baseAmount;
  const diffAbs = Math.abs(diff);
  const diffPct = baseAmount === 0 ? 0 : diffAbs / Math.abs(baseAmount);
  const currency = statement.currency ?? transaction.currency ?? "VND";
  return { diff, diffAbs, diffPct, overTolerance: diffPct > TOLERANCE, currency };
}

function formatCurrencyValue(amount: number, currency: string) {
  if (currency === "USD") return formatUSD(amount);
  if (currency === "USDT") {
    return `${new Intl.NumberFormat("vi-VN", { minimumFractionDigits: 2, maximumFractionDigits: 6 }).format(Number(amount))} USDT`;
  }
  return formatVND(amount);
}
