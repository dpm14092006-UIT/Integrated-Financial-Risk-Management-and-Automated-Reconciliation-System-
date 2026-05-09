"use client";

import { CheckCircle2, Clock, XCircle } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { Button } from "../ui/Button";
import { ledgerService, queryClient } from "../../lib/services";
import { formatVND } from "../../lib/formatters";
import type { JournalEntry } from "../../lib/services/LedgerService";
import { PostJournalModal } from "./PostJournalModal";

const LEVEL_COLOR: Record<string, string> = {
  AUTO:              "text-fin-text3",
  ACCOUNTANT:        "text-fin-text2",
  CHIEF_ACCOUNTANT:  "text-amber-400",
  CFO:               "text-fin-red-dk",
};

export function ApprovalWorklist() {
  const [entries, setEntries] = useState<JournalEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [selected, setSelected] = useState<JournalEntry | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await ledgerService.listJournalEntries({ status: "PENDING_APPROVAL", limit: 100 });
      // Cũng lấy DRAFT entries
      const drafts = await ledgerService.listJournalEntries({ status: "DRAFT", limit: 100 });
      setEntries([...data, ...drafts]);
    } catch {
      toast.error("Không tải được danh sách chờ duyệt");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  if (loading) {
    return <div className="text-[12px] text-fin-text2 p-4">Đang tải...</div>;
  }

  if (entries.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center py-8 text-fin-text3 text-[12px]">
        <CheckCircle2 size={24} className="mb-2 text-fin-green-dk" />
        Không có bút toán nào chờ duyệt
      </div>
    );
  }

  return (
    <div className="space-y-2">
      {entries.map((entry) => {
        const levelColor = LEVEL_COLOR[entry.approval_level_required ?? ""] ?? "text-fin-text2";
        const totalDebit = entry.lines.reduce((s, l) => s + Number(l.debit || 0), 0);

        return (
          <div
            key={entry.id}
            className="border border-fin-border rounded bg-fin-bg2 px-3 py-2.5 flex items-center gap-3 hover:border-fin-accent/50 cursor-pointer transition-colors"
            onClick={() => setSelected(entry)}
          >
            <Clock size={13} className="text-amber-400 shrink-0" />

            <div className="flex-1 min-w-0">
              <div className="flex items-center gap-2">
                <span className="text-[12px] font-medium text-fin-text0 truncate">{entry.reference}</span>
                <span className={`text-[10px] font-medium ${levelColor}`}>
                  {entry.approval_level_required ?? "—"}
                </span>
                {entry.is_reversing && (
                  <span className="text-[9px] px-1.5 py-0.5 rounded bg-fin-red-bg text-fin-red-dk border border-fin-red-md/30">
                    REVERSING
                  </span>
                )}
              </div>
              <div className="text-[10px] text-fin-text2 mt-0.5 truncate">
                {entry.description} · {entry.entry_date} · by <span className="text-fin-text1">{entry.created_by}</span>
              </div>
            </div>

            <div className="text-right shrink-0">
              <div className="text-[12px] tabular-nums text-fin-text0">{formatVND(totalDebit)}</div>
              <div className="text-[10px] text-fin-text3">{entry.lines.length} dòng</div>
            </div>

            <div className="flex gap-1 shrink-0">
              <div
                title="Approve"
                className="w-6 h-6 rounded flex items-center justify-center border border-fin-green-md/40 text-fin-green-dk hover:bg-fin-green-bg"
                onClick={async (e) => {
                  e.stopPropagation();
                  try {
                    await ledgerService.approveJournal(entry.id);
                    toast.success("Đã approve");
                    await queryClient.invalidateQueries({ queryKey: ["trial-balance"] });
                    load();
                  } catch (err) {
                    toast.error(err instanceof Error ? err.message : "Không thể approve");
                  }
                }}
              >
                <CheckCircle2 size={12} />
              </div>
              <div
                title="Reject"
                className="w-6 h-6 rounded flex items-center justify-center border border-fin-red-md/40 text-fin-red-dk hover:bg-fin-red-bg"
                onClick={(e) => { e.stopPropagation(); setSelected(entry); }}
              >
                <XCircle size={12} />
              </div>
            </div>
          </div>
        );
      })}

      {selected && (
        <PostJournalModal
          open
          onClose={() => setSelected(null)}
          pendingEntry={selected}
          onApproved={load}
        />
      )}
    </div>
  );
}
