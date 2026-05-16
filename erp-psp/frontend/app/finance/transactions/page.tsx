"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import type { FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, Trash2 } from "lucide-react";
import type { ColumnDef } from "@tanstack/react-table";

import DataTable from "../../../components/ui/DataTable";
import { transactionsService, type TransactionPayload, type TransactionRow } from "../../../lib/services";
import { formatVND, formatUSD } from "../../../lib/formatters";

type TxnForm = {
  txn_ref: string;
  txn_date: string;
  value_date: string;
  amount: string;
  currency: string;
  channel: string;
  direction: string;
  txn_type: string;
  counterparty_bank: string;
  counterparty_account: string;
  merchant_code: string;
  transaction_status: string;
  ledger_status: string;
  risk_status: string;
};

const DEFAULT_FORM: TxnForm = {
  txn_ref: "",
  txn_date: new Date().toISOString().slice(0, 16),
  value_date: new Date().toISOString().slice(0, 10),
  amount: "",
  currency: "VND",
  channel: "FIAT",
  direction: "INBOUND",
  txn_type: "NORMAL",
  counterparty_bank: "VCB",
  counterparty_account: "",
  merchant_code: "MRC001",
  transaction_status: "RECEIVED",
  ledger_status: "NONE",
  risk_status: "UNSCORED",
};

function formatAmount(row: TransactionRow) {
  if (row.currency === "USD" || row.currency === "USDT") return formatUSD(Number(row.amount ?? 0));
  return formatVND(Number(row.amount ?? 0));
}

function toForm(row: TransactionRow): TxnForm {
  return {
    txn_ref: row.txn_ref,
    txn_date: new Date(row.txn_date).toISOString().slice(0, 16),
    value_date: row.value_date ? String(row.value_date).slice(0, 10) : "",
    amount: String(row.amount ?? ""),
    currency: row.currency,
    channel: row.channel,
    direction: row.direction,
    txn_type: row.txn_type,
    counterparty_bank: row.counterparty_bank ?? "",
    counterparty_account: row.counterparty_account ?? "",
    merchant_code: row.merchant_code ?? "",
    transaction_status: row.transaction_status,
    ledger_status: row.ledger_status,
    risk_status: row.risk_status,
  };
}

function toPayload(form: TxnForm): TransactionPayload {
  return {
    txn_ref: form.txn_ref.trim(),
    txn_date: new Date(form.txn_date).toISOString(),
    value_date: form.value_date || null,
    amount: Number(form.amount),
    currency: form.currency,
    channel: form.channel,
    direction: form.direction,
    txn_type: form.txn_type,
    counterparty_bank: form.counterparty_bank || null,
    counterparty_account: form.counterparty_account || null,
    merchant_code: form.merchant_code || null,
    transaction_status: form.transaction_status,
    ledger_status: form.ledger_status,
    risk_status: form.risk_status,
    workflow_status: "NONE",
    compliance_status: "NOT_APPLICABLE",
  };
}

export default function TransactionsPage() {
  const queryClient = useQueryClient();
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [editing, setEditing] = useState<TransactionRow | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [form, setForm] = useState<TxnForm>(DEFAULT_FORM);
  const limit = 1000;

  useEffect(() => {
    const timer = window.setTimeout(() => setSearch(searchInput.trim()), 350);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  const { data, isLoading, isError, dataUpdatedAt } = useQuery({
    queryKey: ["transactions", { search, limit }],
    queryFn: () => transactionsService.list({ search: search || undefined, limit }),
    retry: 1,
    refetchInterval: 30000,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
    staleTime: 10000,
  });

  const refresh = useCallback(() => {
    queryClient.invalidateQueries({ queryKey: ["transactions"] });
  }, [queryClient]);

  useEffect(() => {
    const onImportSignal = (event: StorageEvent) => {
      if (event.key === "sentinel:transactions:last-import") refresh();
    };
    window.addEventListener("storage", onImportSignal);
    return () => window.removeEventListener("storage", onImportSignal);
  }, [refresh]);

  const createMutation = useMutation({
    mutationFn: (payload: TransactionPayload) => transactionsService.create(payload),
    onSuccess: () => {
      setFormOpen(false);
      refresh();
    },
  });

  const updateMutation = useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: TransactionPayload }) => transactionsService.update(id, payload),
    onSuccess: () => {
      setFormOpen(false);
      setEditing(null);
      refresh();
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => transactionsService.remove(id),
    onSuccess: refresh,
  });

  const rows = data?.items ?? [];
  const total = data?.total ?? 0;
  const updatedAt = dataUpdatedAt ? new Date(dataUpdatedAt).toLocaleTimeString("vi-VN") : "--:--";
  const isSaving = createMutation.isPending || updateMutation.isPending;

  const openCreate = () => {
    setEditing(null);
    setForm({ ...DEFAULT_FORM, txn_ref: `PSP-${Date.now()}` });
    setFormOpen(true);
  };

  const openEdit = useCallback((row: TransactionRow) => {
    setEditing(row);
    setForm(toForm(row));
    setFormOpen(true);
  }, []);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const payload = toPayload(form);
    if (editing) updateMutation.mutate({ id: editing.id, payload });
    else createMutation.mutate(payload);
  };

  const remove = useCallback((row: TransactionRow) => {
    if (!window.confirm(`Xóa giao dịch ${row.txn_ref}?`)) return;
    deleteMutation.mutate(row.id);
  }, [deleteMutation]);

  const columns = useMemo<ColumnDef<TransactionRow>[]>(
    () => [
      { accessorKey: "txn_ref", header: "Txn ref" },
      { accessorKey: "txn_date", header: "Ngày", cell: ({ row }) => new Date(row.original.txn_date).toLocaleString("vi-VN") },
      { accessorKey: "amount", header: "Số tiền", cell: ({ row }) => <span className="num">{formatAmount(row.original)}</span> },
      { accessorKey: "currency", header: "CCY" },
      { accessorKey: "channel", header: "Kênh" },
      { accessorKey: "direction", header: "Chiều" },
      { accessorKey: "counterparty_bank", header: "Bank" },
      { accessorKey: "merchant_code", header: "Merchant" },
      { accessorKey: "transaction_status", header: "Status" },
      { accessorKey: "risk_status", header: "Risk" },
      {
        id: "actions",
        header: "",
        enableSorting: false,
        cell: ({ row }) => (
          <div className="flex items-center gap-1">
            <button type="button" className="tb-iconbtn" title="Sửa" onClick={() => openEdit(row.original)}>
              <Pencil size={13} />
            </button>
            <button type="button" className="tb-iconbtn" title="Xóa" onClick={() => remove(row.original)} disabled={deleteMutation.isPending}>
              <Trash2 size={13} />
            </button>
          </div>
        ),
      },
    ],
    [deleteMutation.isPending, openEdit, remove]
  );

  return (
    <>
      <div className="ph">
        <div>
          <div className="ph-title">Giao dịch · Transactions</div>
          <div className="ph-sub">
            {total.toLocaleString("vi-VN")} giao dịch trong database · hiển thị {rows.length.toLocaleString("vi-VN")} dòng gần nhất · tự cập nhật mỗi 30s · cập nhật {updatedAt}
          </div>
        </div>
        <div className="ph-act">
          <input
            value={searchInput}
            onChange={(event) => setSearchInput(event.target.value)}
            placeholder="Tìm theo txn_ref, bank, account, merchant..."
            className="journal-input"
            style={{ width: 320 }}
          />
          <button className="bt dark" onClick={openCreate}>
            <Plus size={13} /> Thêm giao dịch
          </button>
        </div>
      </div>

      <div className="erp-body">
        <div className="pn">
          <div className="pn-h">
            <div className="pn-t">Bảng transactions</div>
            <div className="pn-sub">{isLoading ? "Đang tải..." : isError ? "Không tải được dữ liệu" : "Quyền kế toán: thêm, sửa, xóa"}</div>
          </div>
          <DataTable
            columns={columns}
            data={rows}
            isLoading={isLoading}
            enableColumnVisibility
            enableSearch={false}
            enablePagination={false}
            tableMaxHeight="calc(100vh - 305px)"
          />
        </div>
      </div>

      {formOpen && (
        <div className="modal-backdrop">
          <form className="modal-card" onSubmit={submit} style={{ maxWidth: 860 }}>
            <div className="modal-head">
              <div className="modal-title">{editing ? "Sửa giao dịch" : "Thêm giao dịch"}</div>
              <button type="button" className="tb-iconbtn" onClick={() => setFormOpen(false)}>
                ×
              </button>
            </div>
            <div className="grid gap-3" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(180px,1fr))" }}>
              <Field label="Txn ref" value={form.txn_ref} onChange={(txn_ref) => setForm((prev) => ({ ...prev, txn_ref }))} required />
              <Field label="Ngày giao dịch" type="datetime-local" value={form.txn_date} onChange={(txn_date) => setForm((prev) => ({ ...prev, txn_date }))} required />
              <Field label="Value date" type="date" value={form.value_date} onChange={(value_date) => setForm((prev) => ({ ...prev, value_date }))} />
              <Field label="Số tiền" type="number" value={form.amount} onChange={(amount) => setForm((prev) => ({ ...prev, amount }))} required />
              <Select label="Tiền tệ" value={form.currency} options={["VND", "USD", "USDT"]} onChange={(currency) => setForm((prev) => ({ ...prev, currency }))} />
              <Select label="Kênh" value={form.channel} options={["FIAT", "EWALLET", "CRYPTO"]} onChange={(channel) => setForm((prev) => ({ ...prev, channel }))} />
              <Select label="Chiều" value={form.direction} options={["INBOUND", "OUTBOUND"]} onChange={(direction) => setForm((prev) => ({ ...prev, direction }))} />
              <Select label="Loại" value={form.txn_type} options={["NORMAL", "CHARGEBACK", "REFUND", "REVERSAL", "SETTLEMENT", "FEE"]} onChange={(txn_type) => setForm((prev) => ({ ...prev, txn_type }))} />
              <Field label="Bank" value={form.counterparty_bank} onChange={(counterparty_bank) => setForm((prev) => ({ ...prev, counterparty_bank }))} />
              <Field label="Tài khoản đối ứng" value={form.counterparty_account} onChange={(counterparty_account) => setForm((prev) => ({ ...prev, counterparty_account }))} />
              <Field label="Merchant" value={form.merchant_code} onChange={(merchant_code) => setForm((prev) => ({ ...prev, merchant_code }))} />
              <Select label="Trạng thái" value={form.transaction_status} options={["RECEIVED", "VALIDATING", "VALIDATED", "PROCESSING", "COMPLETED", "FAILED", "CLOSED"]} onChange={(transaction_status) => setForm((prev) => ({ ...prev, transaction_status }))} />
              <Select label="Ledger" value={form.ledger_status} options={["NONE", "DRAFT", "PENDING_APPROVAL", "POSTED", "REVERSED", "REJECTED"]} onChange={(ledger_status) => setForm((prev) => ({ ...prev, ledger_status }))} />
              <Select label="Risk" value={form.risk_status} options={["UNSCORED", "PRE_SCREENING", "BLOCKED", "CLEARED", "ML_SCORING", "SCORED", "FALLBACK_SCORED", "UNDER_REVIEW", "REVIEWED"]} onChange={(risk_status) => setForm((prev) => ({ ...prev, risk_status }))} />
            </div>
            <div className="modal-actions">
              <button type="button" className="bt" onClick={() => setFormOpen(false)} disabled={isSaving}>
                Hủy
              </button>
              <button type="submit" className="bt dark" disabled={isSaving}>
                {isSaving ? "Đang lưu..." : "Lưu"}
              </button>
            </div>
          </form>
        </div>
      )}
    </>
  );
}

function Field({
  label,
  value,
  onChange,
  type = "text",
  required,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  type?: string;
  required?: boolean;
}) {
  return (
    <label className="c gap-1">
      <span className="muted text-[10px] uppercase tracking-wide">{label}</span>
      <input className="journal-input" type={type} value={value} onChange={(event) => onChange(event.target.value)} required={required} />
    </label>
  );
}

function Select({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: string;
  options: string[];
  onChange: (value: string) => void;
}) {
  return (
    <label className="c gap-1">
      <span className="muted text-[10px] uppercase tracking-wide">{label}</span>
      <select className="journal-input" value={value} onChange={(event) => onChange(event.target.value)}>
        {options.map((option) => (
          <option key={option}>{option}</option>
        ))}
      </select>
    </label>
  );
}
