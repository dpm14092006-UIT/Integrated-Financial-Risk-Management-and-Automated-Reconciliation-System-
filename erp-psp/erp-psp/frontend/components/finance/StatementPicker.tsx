"use client";

import { useMemo, useRef, useState } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";

import AmountDisplay from "../shared/AmountDisplay";
import { formatDate, formatUSD, formatVND } from "../../lib/formatters";
import {
  BankCode,
  BankStatement,
  StatementFilters,
  Transaction,
  usePendingStatements,
} from "../../hooks/useManualMatch";

const TOLERANCE = Number(process.env.NEXT_PUBLIC_RECON_TOLERANCE ?? "0.005");

interface StatementPickerProps {
  transaction: Transaction;
  selectedStatement: BankStatement | null;
  onSelect: (statement: BankStatement | null) => void;
}

interface DiffMeta {
  diff: number;
  diffAbs: number;
  diffPct: number;
  withinTolerance: boolean;
  currency: string;
}

export default function StatementPicker({ transaction, selectedStatement, onSelect }: StatementPickerProps) {
  const [search, setSearch] = useState("");
  const [bankCode, setBankCode] = useState<BankCode | "">("");
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");

  const statusFilter: StatementFilters["status"] = transaction.match_type === "PARTIAL" ? "PARTIAL" : "UNMATCHED";
  const filters = useMemo<StatementFilters>(
    () => ({
      status: statusFilter,
      bank_code: bankCode || undefined,
      from_date: fromDate || undefined,
      to_date: toDate || undefined,
    }),
    [statusFilter, bankCode, fromDate, toDate]
  );

  const { data = [], isLoading, error } = usePendingStatements(filters);

  const filteredStatements = useMemo(() => {
    const keyword = search.trim().toLowerCase();
    if (!keyword) return data;
    return data.filter((statement) => {
      const haystack = `${statement.statement_ref} ${statement.description} ${statement.amount}`.toLowerCase();
      return haystack.includes(keyword);
    });
  }, [data, search]);

  const highlightStatementId = transaction.match_type === "PARTIAL" ? transaction.statement_id : undefined;

  const listParentRef = useRef<HTMLDivElement>(null);
  const shouldVirtualize = filteredStatements.length > 100;
  const rowVirtualizer = useVirtualizer({
    count: filteredStatements.length,
    getScrollElement: () => listParentRef.current,
    estimateSize: () => 72,
    overscan: 6,
  });

  const preview = selectedStatement ? getDiffMeta(transaction, selectedStatement) : null;
  const tolerancePct = TOLERANCE * 100;

  return (
    <div className="statement-picker">
      <input
        className="table-search"
        placeholder="Tìm theo số tiền, mô tả..."
        value={search}
        onChange={(event) => setSearch(event.target.value)}
      />

      <div className="statement-filter-row">
        <select value={bankCode} onChange={(event) => setBankCode(event.target.value as BankCode | "")}
        >
          <option value="">Tất cả ngân hàng</option>
          <option value="VCB">VCB</option>
          <option value="CTB">CTB</option>
          <option value="BINANCE">Binance</option>
        </select>
        <input
          type="date"
          value={fromDate}
          onChange={(event) => setFromDate(event.target.value)}
          aria-label="Từ ngày"
        />
        <input
          type="date"
          value={toDate}
          onChange={(event) => setToDate(event.target.value)}
          aria-label="Đến ngày"
        />
      </div>

      <div
        ref={listParentRef}
        className={`statement-list ${shouldVirtualize ? "virtual" : ""}`}
      >
        {isLoading && <div className="statement-empty">Đang tải statements...</div>}
        {!isLoading && error && <div className="statement-empty">Không thể tải statements.</div>}
        {!isLoading && !error && filteredStatements.length === 0 && (
          <div className="statement-empty">Không tìm thấy statement phù hợp.</div>
        )}
        {!isLoading && !error && filteredStatements.length > 0 && (
          shouldVirtualize ? (
            <div style={{ height: rowVirtualizer.getTotalSize(), position: "relative" }}>
              {rowVirtualizer.getVirtualItems().map((virtualRow) => {
                const statement = filteredStatements[virtualRow.index];
                return (
                  <div
                    key={statement.id}
                    style={{
                      position: "absolute",
                      top: 0,
                      left: 0,
                      width: "100%",
                      transform: `translateY(${virtualRow.start}px)`,
                    }}
                  >
                    <StatementRow
                      transaction={transaction}
                      statement={statement}
                      selected={selectedStatement?.id === statement.id}
                      highlight={highlightStatementId === statement.id}
                      onSelect={onSelect}
                    />
                  </div>
                );
              })}
            </div>
          ) : (
            filteredStatements.map((statement) => (
              <StatementRow
                key={statement.id}
                transaction={transaction}
                statement={statement}
                selected={selectedStatement?.id === statement.id}
                highlight={highlightStatementId === statement.id}
                onSelect={onSelect}
              />
            ))
          )
        )}
      </div>

      {preview && (
        <div className={`statement-preview ${preview.withinTolerance ? "ok" : "warn"}`}>
          Chênh lệch: {formatCurrencyValue(preview.diffAbs, preview.currency)} ({(preview.diffPct * 100).toFixed(2)}%) — {preview.withinTolerance ? `Trong tolerance ±${tolerancePct}%` : "VƯỢT tolerance, cần xác nhận thủ công"}
        </div>
      )}
    </div>
  );
}

interface StatementRowProps {
  transaction: Transaction;
  statement: BankStatement;
  selected: boolean;
  highlight: boolean;
  onSelect: (statement: BankStatement | null) => void;
}

function StatementRow({ transaction, statement, selected, highlight, onSelect }: StatementRowProps) {
  const diff = getDiffMeta(transaction, statement);
  const diffLabel = diff.diff === 0 ? "Khớp" : formatCurrencyValue(diff.diff, diff.currency);

  return (
    <label
      className={`statement-row ${selected ? "selected" : ""} ${highlight ? "highlight" : ""}`}
    >
      <input
        type="radio"
        name="statement"
        checked={selected}
        onChange={() => onSelect(statement)}
        aria-label={`Chọn statement ${statement.statement_ref}`}
      />
      <div className="statement-main">
        <div className="statement-title">
          <div>
            <span className="statement-ref">{statement.statement_ref}</span>
            <span className="statement-date">{formatDate(statement.txn_date)}</span>
          </div>
          <span className="statement-amount">
            <AmountDisplay amount={statement.amount ?? 0} currency={statement.currency ?? transaction.currency} />
          </span>
        </div>
        <div className="statement-meta">
          <span className={`statement-diff ${diff.diff === 0 ? "exact" : "off"}`}>{diffLabel}</span>
          <span className="statement-desc" title={statement.description}>
            {statement.description}
          </span>
        </div>
      </div>
    </label>
  );
}

function getDiffMeta(transaction: Transaction, statement: BankStatement): DiffMeta {
  const baseAmount = Number(transaction.amount ?? 0);
  const diff = Number(statement.amount ?? 0) - baseAmount;
  const diffAbs = Math.abs(diff);
  const diffPct = baseAmount === 0 ? 0 : diffAbs / Math.abs(baseAmount);
  const currency = statement.currency ?? transaction.currency ?? "VND";

  return {
    diff,
    diffAbs,
    diffPct,
    withinTolerance: diffPct <= TOLERANCE,
    currency,
  };
}

function formatCurrencyValue(amount: number, currency: string) {
  if (currency === "USD") return formatUSD(amount);
  if (currency === "USDT") {
    return `${new Intl.NumberFormat("vi-VN", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 6,
    }).format(Number(amount))} USDT`;
  }
  return formatVND(amount);
}
