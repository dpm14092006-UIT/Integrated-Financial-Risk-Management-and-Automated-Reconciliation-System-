"use client";

import { AlertTriangle, GitMerge, X, Loader2 } from "lucide-react";
import { toast } from "sonner";

import { Button } from "../ui/Button";
import { useResolveItem, type ReconciliationItem } from "../../hooks/useReconciliation";
import { formatVND } from "../../lib/formatters";

interface PartialMatchModalProps {
  item: ReconciliationItem;
  onClose: () => void;
}

export function PartialMatchModal({ item, onClose }: PartialMatchModalProps) {
  const resolve = useResolveItem();

  const txnRef = item.txn_ref ?? item.transaction_id ?? item.id.slice(0, 8).toUpperCase();
  const internalAmount = Number(item.amount ?? 0);
  const diffAmount = Number(item.difference_amount ?? 0);
  const bankAmount = internalAmount + diffAmount; // bank = internal + (negative diff)
  const ratio = internalAmount > 0 ? (diffAmount / internalAmount) * 100 : 0;
  const reason = item.difference_reason ?? "Phí ngân hàng (MDR)";
  const bank = item.bank ?? "Vietcombank";
  const date = item.date ?? new Date().toLocaleDateString("vi-VN");

  const handleAction = async (action: "accept" | "reject" | "manual") => {
    try {
      await resolve.mutateAsync({ id: item.id, action, status: item.match_type });
      const msg =
        action === "accept"
          ? "Đã hạch toán bút toán đề xuất"
          : action === "reject"
            ? "Đã từ chối — chuyển sang manual queue"
            : "Đã giao reviewer xử lý";
      toast.success(msg);
      onClose();
    } catch {
      toast.error("Xử lý thất bại — vui lòng thử lại");
    }
  };

  const submitting = resolve.isPending;

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/50 p-6" onClick={onClose}>
      <div
        className="bg-white border border-fin-border rounded-md w-full max-w-[420px] overflow-hidden shadow-[0_8px_30px_rgba(0,0,0,0.18)]"
        onClick={(e) => e.stopPropagation()}
      >
        {/* head */}
        <div className="px-4 py-3.5 border-b border-fin-border flex items-center gap-2">
          <GitMerge size={14} className="text-fin-amber" />
          <div className="font-display text-[13px] font-medium text-fin-text0">
            Khớp một phần — {txnRef}
          </div>
          <button
            onClick={onClose}
            className="ml-auto w-[22px] h-[22px] rounded border border-fin-border bg-transparent hover:bg-fin-bg2 flex items-center justify-center text-fin-text2"
          >
            <X size={12} />
          </button>
        </div>

        {/* body */}
        <div className="px-4 py-3.5">
          {/* detail-grid */}
          <div className="grid grid-cols-2 gap-2 mb-3.5">
            <DetailItem label="INTERNAL TXN" value={formatVND(internalAmount)} />
            <DetailItem label="BANK STATEMENT" value={formatVND(bankAmount)} />
            <DetailItem label="NGÂN HÀNG" value={bank} />
            <DetailItem label="NGÀY GIAO DỊCH" value={date} />
          </div>

          {/* diff-box */}
          <div className="bg-fin-amber-bg border border-[#f5c842] rounded-sm px-3 py-2.5 mb-3.5">
            <div className="text-[10px] text-fin-amber font-medium mb-1.5 flex items-center gap-1">
              <AlertTriangle size={11} />
              Chênh lệch phát hiện
            </div>
            <DiffRow label="Chênh lệch:" highlight={formatVND(diffAmount)} />
            <DiffRow
              label="Tỷ lệ:"
              value={`${ratio.toFixed(2)}% (${Math.abs(ratio) <= 0.5 ? "trong tolerance ±0.5%" : "ngoài tolerance"})`}
            />
            <DiffRow label="Nguyên nhân:" value={reason} />
          </div>

          {/* suggested entry */}
          <div className="bg-fin-bg2 border border-fin-border rounded-sm px-3 py-2.5 mb-3.5 text-[10px]">
            <div className="text-fin-text2 mb-1.5 text-[9px] tracking-widest2 uppercase">
              BÚT TOÁN ĐỀ XUẤT (AUTO-GENERATE)
            </div>
            <div className="flex justify-between py-0.5 border-b border-[#eee]">
              <span className="text-fin-blue-md">6111 — Chi phí phí ngân hàng</span>
              <span className="text-fin-green-md">DR {formatVND(Math.abs(diffAmount))}</span>
            </div>
            <div className="flex justify-between py-0.5">
              <span className="text-fin-blue-md">1121 — {bank} VND</span>
              <span className="text-fin-red-md">CR {formatVND(Math.abs(diffAmount))}</span>
            </div>
          </div>

          {/* actions */}
          <div className="grid grid-cols-3 gap-1.5">
            <ActionButton
              variant="primary"
              disabled={submitting}
              onClick={() => handleAction("accept")}
            >
              <span>Chấp nhận<br />& hạch toán</span>
              <span className="text-[9px] opacity-75 mt-0.5">1 click · auto-post</span>
            </ActionButton>
            <ActionButton
              variant="danger"
              disabled={submitting}
              onClick={() => handleAction("reject")}
            >
              <span>Từ chối</span>
              <span className="text-[9px] opacity-75 mt-0.5">→ manual queue</span>
            </ActionButton>
            <ActionButton
              variant="ghost"
              disabled={submitting}
              onClick={() => handleAction("manual")}
            >
              <span>Chỉ định</span>
              <span className="text-[9px] opacity-75 mt-0.5">assign reviewer</span>
            </ActionButton>
          </div>

          {submitting && (
            <div className="mt-2 flex items-center justify-center gap-1.5 text-[10px] text-fin-text2">
              <Loader2 size={11} className="animate-spin" />
              Đang xử lý...
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function DetailItem({ label, value }: { label: string; value: string }) {
  return (
    <div className="bg-fin-bg2 rounded-sm px-2.5 py-2">
      <div className="text-[9px] text-fin-text2 tracking-widest2 mb-0.5">{label}</div>
      <div className="text-[12px] font-medium text-fin-text0 tabular-nums">{value}</div>
    </div>
  );
}

function DiffRow({ label, value, highlight }: { label: string; value?: string; highlight?: string }) {
  return (
    <div className="flex justify-between text-[11px] mb-0.5">
      <span className="text-fin-text2">{label}</span>
      {highlight ? (
        <span className="text-fin-amber font-medium">{highlight}</span>
      ) : (
        <span className="font-medium text-fin-text0 tabular-nums">{value}</span>
      )}
    </div>
  );
}

function ActionButton({
  variant,
  disabled,
  onClick,
  children,
}: {
  variant: "primary" | "danger" | "ghost";
  disabled?: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  const map = {
    primary: "bg-fin-green-bg border-fin-green-md text-fin-green-dk hover:bg-fin-green-md hover:text-white",
    danger: "bg-fin-red-bg border-fin-red-md text-fin-red-dk hover:bg-fin-red-md hover:text-white",
    ghost: "bg-fin-bg2 border-fin-border text-fin-text2 hover:bg-fin-border",
  };
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      className={`px-1 py-2 rounded-sm cursor-pointer font-mono text-[10px] border text-center transition-all flex flex-col items-center disabled:opacity-50 ${map[variant]}`}
    >
      {children}
    </button>
  );
}
