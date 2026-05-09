"use client";

import { CheckCircle2, Clock, Plus, Trash2, X } from "lucide-react";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { Button } from "../ui/Button";
import { ledgerService, queryClient } from "../../lib/services";
import { formatVND } from "../../lib/formatters";
import type { JournalEntry } from "../../lib/services/LedgerService";

interface PostJournalModalProps {
  open: boolean;
  onClose: () => void;
  /** Nếu truyền vào → chế độ approve/reject thay vì tạo mới */
  pendingEntry?: JournalEntry;
  onApproved?: () => void;
}

interface DraftLine {
  account_id: string;
  account_code: string;
  debit: string;
  credit: string;
  memo: string;
}

const ACCOUNT_OPTIONS = [
  { id: "1111", code: "1111", name: "Tiền mặt" },
  { id: "1121", code: "1121", name: "VCB VND" },
  { id: "1122", code: "1122", name: "Citibank USD" },
  { id: "1131", code: "1131", name: "E-wallet Clearing" },
  { id: "131",  code: "131",  name: "Merchant Receivable" },
  { id: "331",  code: "331",  name: "Merchant Payable" },
  { id: "511",  code: "511",  name: "Transaction Fee Revenue" },
  { id: "512",  code: "512",  name: "FX Revenue" },
  { id: "611",  code: "611",  name: "Acquiring Bank Fee" },
  { id: "635",  code: "635",  name: "FX Loss" },
  { id: "642",  code: "642",  name: "Compliance Cost" },
  { id: "811",  code: "811",  name: "Fraud Loss" },
  { id: "821",  code: "821",  name: "Chargeback Loss" },
  { id: "831",  code: "831",  name: "Unrealized FX Gain/Loss" },
];

const STATUS_LABEL: Record<string, { label: string; color: string }> = {
  DRAFT:            { label: "Draft",           color: "text-fin-text2" },
  PENDING_APPROVAL: { label: "Chờ duyệt",       color: "text-amber-400" },
  POSTED:           { label: "Đã post",          color: "text-fin-green-dk" },
  REJECTED:         { label: "Bị từ chối",       color: "text-fin-red-dk" },
  REVERSED:         { label: "Đã đảo bút toán",  color: "text-fin-text3" },
};

export function PostJournalModal({ open, onClose, pendingEntry, onApproved }: PostJournalModalProps) {
  const [entryDate, setEntryDate] = useState(new Date().toISOString().slice(0, 10));
  const [reference, setReference] = useState(`MAN-${Date.now().toString().slice(-6)}`);
  const [description, setDescription] = useState("Manual journal entry");
  const [lines, setLines] = useState<DraftLine[]>([
    { account_id: "1121", account_code: "1121", debit: "0", credit: "0", memo: "" },
    { account_id: "511",  account_code: "511",  debit: "0", credit: "0", memo: "" },
  ]);
  const [submitMode, setSubmitMode] = useState<"draft" | "direct">("draft");
  const [submitting, setSubmitting] = useState(false);
  const [rejectReason, setRejectReason] = useState("");
  const [showRejectInput, setShowRejectInput] = useState(false);

  const totals = useMemo(() => {
    const debit  = lines.reduce((sum, l) => sum + Number(l.debit  || 0), 0);
    const credit = lines.reduce((sum, l) => sum + Number(l.credit || 0), 0);
    return { debit, credit, diff: debit - credit, balanced: Math.abs(debit - credit) < 0.01 && debit > 0 };
  }, [lines]);

  if (!open) return null;

  const updateLine = (index: number, patch: Partial<DraftLine>) =>
    setLines((cur) => cur.map((l, i) => (i === index ? { ...l, ...patch } : l)));

  const buildPayload = () => ({
    entry_date:  entryDate,
    reference,
    description,
    lines: lines.map((l) => ({
      account_id: l.account_id,
      debit:  l.debit  || "0",
      credit: l.credit || "0",
      currency: "VND",
      memo:   l.memo || null,
    })),
  });

  const handleSubmit = async () => {
    if (!totals.balanced) return;
    setSubmitting(true);
    try {
      if (submitMode === "draft") {
        await ledgerService.createDraft(buildPayload());
        await queryClient.invalidateQueries({ queryKey: ["journal-entries"] });
        toast.success("Draft đã tạo — chờ approval");
      } else {
        await ledgerService.postJournalEntry({ ...buildPayload(), created_by: "system" });
        await queryClient.invalidateQueries({ queryKey: ["trial-balance"] });
        toast.success("Đã post bút toán trực tiếp");
      }
      onClose();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Backend từ chối bút toán");
    } finally {
      setSubmitting(false);
    }
  };

  const handleApprove = async () => {
    if (!pendingEntry) return;
    setSubmitting(true);
    try {
      await ledgerService.approveJournal(pendingEntry.id);
      await queryClient.invalidateQueries({ queryKey: ["journal-entries"] });
      await queryClient.invalidateQueries({ queryKey: ["trial-balance"] });
      toast.success("Bút toán đã được duyệt và post");
      onApproved?.();
      onClose();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Không thể approve");
    } finally {
      setSubmitting(false);
    }
  };

  const handleReject = async () => {
    if (!pendingEntry || rejectReason.length < 5) return;
    setSubmitting(true);
    try {
      await ledgerService.rejectJournal(pendingEntry.id, rejectReason);
      await queryClient.invalidateQueries({ queryKey: ["journal-entries"] });
      toast.success("Bút toán đã bị từ chối");
      onApproved?.();
      onClose();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Không thể reject");
    } finally {
      setSubmitting(false);
    }
  };

  // ── Chế độ approve/reject pending entry ───────────────────────────────────
  if (pendingEntry) {
    const statusInfo = STATUS_LABEL[pendingEntry.status] ?? { label: pendingEntry.status, color: "text-fin-text2" };
    return (
      <div className="fixed inset-0 z-50 grid place-items-center bg-black/40 p-5" onClick={onClose}>
        <div className="w-full max-w-[640px] bg-fin-bg1 border border-fin-border rounded-md shadow-xl overflow-hidden" onClick={(e) => e.stopPropagation()}>
          <header className="px-4 py-3 border-b border-fin-border flex items-center gap-2">
            <Clock size={14} className="text-amber-400" />
            <div>
              <div className="font-display text-[14px] text-fin-text0 font-medium">Duyệt bút toán</div>
              <div className="text-[10px] text-fin-text2">{pendingEntry.reference} · <span className={statusInfo.color}>{statusInfo.label}</span></div>
            </div>
            <button onClick={onClose} className="ml-auto w-7 h-7 border border-fin-border rounded-sm flex items-center justify-center text-fin-text2 hover:bg-fin-bg2">
              <X size={14} />
            </button>
          </header>

          <div className="p-4 space-y-3 text-[12px]">
            <div className="grid grid-cols-2 gap-3 text-fin-text2">
              <div><span className="text-fin-text3 text-[10px] uppercase tracking-widest2">Ngày</span><div className="text-fin-text0">{pendingEntry.entry_date}</div></div>
              <div><span className="text-fin-text3 text-[10px] uppercase tracking-widest2">Created by</span><div className="text-fin-text0">{pendingEntry.created_by}</div></div>
              <div className="col-span-2"><span className="text-fin-text3 text-[10px] uppercase tracking-widest2">Description</span><div className="text-fin-text0">{pendingEntry.description}</div></div>
              {pendingEntry.approval_level_required && (
                <div><span className="text-fin-text3 text-[10px] uppercase tracking-widest2">Cần level</span><div className="text-amber-400 font-medium">{pendingEntry.approval_level_required}</div></div>
              )}
            </div>

            <div className="border border-fin-border rounded overflow-hidden">
              <table className="w-full text-[11px]">
                <thead>
                  <tr className="bg-fin-bg0">
                    <th className="tbl-head text-fin-text2">Account</th>
                    <th className="tbl-head text-right text-fin-text2">Debit</th>
                    <th className="tbl-head text-right text-fin-text2">Credit</th>
                    <th className="tbl-head text-fin-text2">Memo</th>
                  </tr>
                </thead>
                <tbody>
                  {pendingEntry.lines.map((line, i) => (
                    <tr key={i} className="border-t border-fin-border">
                      <td className="tbl-cell">{String(line.account_id)}</td>
                      <td className="tbl-cell text-right tabular-nums">{Number(line.debit || 0) > 0 ? formatVND(Number(line.debit)) : "—"}</td>
                      <td className="tbl-cell text-right tabular-nums">{Number(line.credit || 0) > 0 ? formatVND(Number(line.credit)) : "—"}</td>
                      <td className="tbl-cell text-fin-text2">{line.memo ?? ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {showRejectInput && (
              <div>
                <div className="text-[10px] uppercase tracking-widest2 text-fin-text3 mb-1">Lý do từ chối</div>
                <input
                  autoFocus
                  value={rejectReason}
                  onChange={(e) => setRejectReason(e.target.value)}
                  className="journal-input w-full"
                  placeholder="Nhập lý do từ chối (tối thiểu 5 ký tự)..."
                />
              </div>
            )}
          </div>

          <footer className="px-4 py-3 border-t border-fin-border flex justify-end gap-2">
            <Button variant="secondary" onClick={onClose}>Đóng</Button>
            {!showRejectInput ? (
              <>
                <Button variant="secondary" onClick={() => setShowRejectInput(true)} disabled={submitting}>
                  Từ chối
                </Button>
                <Button variant="primary" onClick={handleApprove} disabled={submitting}>
                  {submitting ? "Đang duyệt..." : "Approve & Post"}
                </Button>
              </>
            ) : (
              <>
                <Button variant="secondary" onClick={() => setShowRejectInput(false)}>Hủy</Button>
                <Button
                  variant="primary"
                  onClick={handleReject}
                  disabled={submitting || rejectReason.length < 5}
                  className="bg-fin-red-md hover:bg-fin-red-dk"
                >
                  {submitting ? "Đang từ chối..." : "Xác nhận từ chối"}
                </Button>
              </>
            )}
          </footer>
        </div>
      </div>
    );
  }

  // ── Chế độ tạo mới ────────────────────────────────────────────────────────
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/40 p-5" onClick={onClose}>
      <div className="w-full max-w-[720px] bg-fin-bg1 border border-fin-border rounded-md shadow-xl overflow-hidden" onClick={(e) => e.stopPropagation()}>
        <header className="px-4 py-3 border-b border-fin-border flex items-center gap-2">
          <div>
            <div className="font-display text-[14px] text-fin-text0 font-medium">Tạo bút toán</div>
            <div className="text-[10px] text-fin-text2">Draft → Approval → Posted</div>
          </div>
          <div className="ml-auto flex items-center gap-2">
            {/* Mode toggle */}
            <div className="flex rounded border border-fin-border overflow-hidden text-[10px]">
              <button
                onClick={() => setSubmitMode("draft")}
                className={`px-2 py-1 ${submitMode === "draft" ? "bg-fin-accent text-white" : "bg-fin-bg2 text-fin-text2 hover:bg-fin-bg0"}`}
              >
                Draft
              </button>
              <button
                onClick={() => setSubmitMode("direct")}
                className={`px-2 py-1 ${submitMode === "direct" ? "bg-fin-accent text-white" : "bg-fin-bg2 text-fin-text2 hover:bg-fin-bg0"}`}
              >
                Direct post
              </button>
            </div>
            <button onClick={onClose} className="w-7 h-7 border border-fin-border rounded-sm flex items-center justify-center text-fin-text2 hover:bg-fin-bg2">
              <X size={14} />
            </button>
          </div>
        </header>

        <div className="p-4 space-y-3">
          <div className="grid grid-cols-4 gap-2">
            <Field label="Ngày">
              <input value={entryDate} onChange={(e) => setEntryDate(e.target.value)} type="date" className="journal-input" />
            </Field>
            <Field label="Reference">
              <input value={reference} onChange={(e) => setReference(e.target.value)} className="journal-input" />
            </Field>
            <Field label="Description" className="col-span-2">
              <input value={description} onChange={(e) => setDescription(e.target.value)} className="journal-input" />
            </Field>
          </div>

          <div className="border border-fin-border rounded overflow-hidden">
            <table className="w-full text-[11px]">
              <thead>
                <tr className="bg-fin-bg0">
                  <th className="tbl-head text-fin-text2">Account</th>
                  <th className="tbl-head text-fin-text2 text-right">Debit</th>
                  <th className="tbl-head text-fin-text2 text-right">Credit</th>
                  <th className="tbl-head text-fin-text2">Memo</th>
                  <th className="tbl-head text-fin-text2 w-8" />
                </tr>
              </thead>
              <tbody>
                {lines.map((line, index) => (
                  <tr key={index} className="border-t border-fin-border">
                    <td className="tbl-cell">
                      <select
                        value={line.account_id}
                        onChange={(e) => {
                          const acct = ACCOUNT_OPTIONS.find((a) => a.id === e.target.value) ?? ACCOUNT_OPTIONS[0];
                          updateLine(index, { account_id: acct.id, account_code: acct.code });
                        }}
                        className="journal-input"
                      >
                        {ACCOUNT_OPTIONS.map((a) => (
                          <option key={a.id} value={a.id}>{a.code} · {a.name}</option>
                        ))}
                      </select>
                    </td>
                    <td className="tbl-cell">
                      <input
                        value={line.debit}
                        onChange={(e) => updateLine(index, { debit: e.target.value, credit: e.target.value !== "0" ? "0" : line.credit })}
                        className="journal-input text-right tabular-nums"
                      />
                    </td>
                    <td className="tbl-cell">
                      <input
                        value={line.credit}
                        onChange={(e) => updateLine(index, { credit: e.target.value, debit: e.target.value !== "0" ? "0" : line.debit })}
                        className="journal-input text-right tabular-nums"
                      />
                    </td>
                    <td className="tbl-cell">
                      <input value={line.memo} onChange={(e) => updateLine(index, { memo: e.target.value })} className="journal-input" />
                    </td>
                    <td className="tbl-cell">
                      <button onClick={() => setLines((cur) => cur.filter((_, i) => i !== index))} className="text-fin-red-md hover:text-fin-red-dk">
                        <Trash2 size={13} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <Button
            variant="secondary"
            size="sm"
            onClick={() => setLines((cur) => [...cur, { account_id: "1121", account_code: "1121", debit: "0", credit: "0", memo: "" }])}
          >
            <Plus size={12} /> Thêm dòng
          </Button>

          <div className={`rounded border px-3 py-2 text-[11px] flex items-center gap-3 ${totals.balanced ? "bg-fin-green-bg border-fin-green-md/40 text-fin-green-dk" : "bg-fin-red-bg border-fin-red-md/40 text-fin-red-dk"}`}>
            <span>DR {formatVND(totals.debit)}</span>
            <span>CR {formatVND(totals.credit)}</span>
            <span className="ml-auto">{totals.balanced ? "Balanced" : `Lệch ${formatVND(Math.abs(totals.diff))}`}</span>
          </div>

          {submitMode === "draft" && (
            <div className="flex items-center gap-1.5 text-[10px] text-amber-400">
              <Clock size={11} />
              Draft sẽ gửi lên approval queue — cần CHIEF_ACCOUNTANT hoặc CFO duyệt mới POSTED.
            </div>
          )}
          {submitMode === "direct" && (
            <div className="flex items-center gap-1.5 text-[10px] text-fin-green-dk">
              <CheckCircle2 size={11} />
              Direct post — chỉ dùng cho system entries (ADMIN). Bút toán được POST ngay lập tức.
            </div>
          )}
        </div>

        <footer className="px-4 py-3 border-t border-fin-border flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Hủy</Button>
          <Button
            variant="primary"
            disabled={!totals.balanced || submitting}
            onClick={handleSubmit}
          >
            {submitting
              ? (submitMode === "draft" ? "Đang tạo draft..." : "Đang post...")
              : (submitMode === "draft" ? "Tạo draft" : "Post journal")}
          </Button>
        </footer>
      </div>
    </div>
  );
}

function Field({ label, children, className = "" }: { label: string; children: React.ReactNode; className?: string }) {
  return (
    <label className={`block ${className}`}>
      <div className="text-[9px] uppercase tracking-widest2 text-fin-text3 mb-1">{label}</div>
      {children}
    </label>
  );
}
