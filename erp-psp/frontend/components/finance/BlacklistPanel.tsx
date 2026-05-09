"use client";

import { Plus, RefreshCw, ShieldAlert, ShieldOff } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { Button } from "../ui/Button";
import { ledgerService } from "../../lib/services";
import type { BlacklistEntry } from "../../lib/services/LedgerService";

const SEVERITY_STYLE: Record<string, string> = {
  LOW:      "bg-fin-bg0 border-fin-border text-fin-text3",
  MEDIUM:   "bg-amber-900/20 border-amber-500/30 text-amber-400",
  HIGH:     "bg-orange-900/20 border-orange-500/30 text-orange-400",
  CRITICAL: "bg-fin-red-bg border-fin-red-md/40 text-fin-red-dk",
};

const ENTRY_TYPE_OPTIONS = [
  "COUNTERPARTY_ACCOUNT",
  "BANK_CODE",
  "MERCHANT_CODE",
  "COUNTRY",
  "NAME_FUZZY",
];

const LIST_NAME_OPTIONS = [
  "INTERNAL_BLACKLIST",
  "OFAC",
  "UN_SANCTIONS",
  "EU_SANCTIONS",
  "SBV_WATCHLIST",
];

interface NewEntryForm {
  entry_type: string;
  value: string;
  list_name: string;
  reason: string;
  severity: string;
  expires_at: string;
}

const EMPTY_FORM: NewEntryForm = {
  entry_type: "COUNTERPARTY_ACCOUNT",
  value: "",
  list_name: "INTERNAL_BLACKLIST",
  reason: "",
  severity: "HIGH",
  expires_at: "",
};

export function BlacklistPanel() {
  const [entries, setEntries] = useState<BlacklistEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [showAdd, setShowAdd] = useState(false);
  const [form, setForm] = useState<NewEntryForm>(EMPTY_FORM);
  const [submitting, setSubmitting] = useState(false);
  const [deactivatingId, setDeactivatingId] = useState<string | null>(null);
  const [deactivateReason, setDeactivateReason] = useState<Record<string, string>>({});
  const [filterSeverity, setFilterSeverity] = useState<string>("ALL");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await ledgerService.listBlacklist({ active_only: true });
      setEntries(data);
    } catch {
      toast.error("Không tải được danh sách blacklist");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const handleAdd = async () => {
    if (!form.value.trim() || !form.reason.trim()) {
      toast.error("Vui lòng điền đầy đủ value và reason");
      return;
    }
    setSubmitting(true);
    try {
      await ledgerService.addBlacklistEntry({
        entry_type: form.entry_type,
        value: form.value.trim(),
        list_name: form.list_name,
        reason: form.reason.trim(),
        severity: form.severity,
        expires_at: form.expires_at || null,
      });
      toast.success("Đã thêm vào blacklist");
      setForm(EMPTY_FORM);
      setShowAdd(false);
      load();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Không thể thêm entry");
    } finally {
      setSubmitting(false);
    }
  };

  const handleDeactivate = async (entryId: string) => {
    const reason = deactivateReason[entryId] ?? "";
    if (reason.length < 5) {
      toast.error("Nhập lý do vô hiệu hóa (tối thiểu 5 ký tự)");
      return;
    }
    setDeactivatingId(entryId);
    try {
      await ledgerService.deactivateBlacklistEntry(entryId, reason);
      toast.success("Đã vô hiệu hóa entry");
      load();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Không thể vô hiệu hóa");
    } finally {
      setDeactivatingId(null);
    }
  };

  const filtered = filterSeverity === "ALL" ? entries : entries.filter((e) => e.severity === filterSeverity);

  return (
    <div className="space-y-3">
      {/* Toolbar */}
      <div className="flex items-center gap-2">
        <div className="flex rounded border border-fin-border overflow-hidden text-[10px]">
          {["ALL", "CRITICAL", "HIGH", "MEDIUM", "LOW"].map((sev) => (
            <button
              key={sev}
              onClick={() => setFilterSeverity(sev)}
              className={`px-2 py-1 ${filterSeverity === sev ? "bg-fin-accent text-white" : "bg-fin-bg2 text-fin-text2 hover:bg-fin-bg0"}`}
            >
              {sev}
            </button>
          ))}
        </div>
        <span className="text-[10px] text-fin-text3 ml-1">{filtered.length} active entries</span>
        <div className="ml-auto flex gap-1">
          <button onClick={load} className="text-fin-text3 hover:text-fin-text1 p-1">
            <RefreshCw size={12} />
          </button>
          <Button variant="secondary" size="sm" onClick={() => setShowAdd((v) => !v)}>
            <Plus size={12} />
            Thêm entry
          </Button>
        </div>
      </div>

      {/* Add form */}
      {showAdd && (
        <div className="border border-fin-accent/40 rounded bg-fin-bg2 p-3 space-y-2">
          <div className="text-[11px] font-medium text-fin-text0 mb-2">Thêm blacklist entry mới</div>
          <div className="grid grid-cols-2 gap-2 text-[11px]">
            <div>
              <div className="text-[9px] uppercase tracking-widest2 text-fin-text3 mb-1">Entry type</div>
              <select value={form.entry_type} onChange={(e) => setForm((f) => ({ ...f, entry_type: e.target.value }))} className="journal-input w-full">
                {ENTRY_TYPE_OPTIONS.map((t) => <option key={t}>{t}</option>)}
              </select>
            </div>
            <div>
              <div className="text-[9px] uppercase tracking-widest2 text-fin-text3 mb-1">List name</div>
              <select value={form.list_name} onChange={(e) => setForm((f) => ({ ...f, list_name: e.target.value }))} className="journal-input w-full">
                {LIST_NAME_OPTIONS.map((l) => <option key={l}>{l}</option>)}
              </select>
            </div>
            <div>
              <div className="text-[9px] uppercase tracking-widest2 text-fin-text3 mb-1">Value</div>
              <input value={form.value} onChange={(e) => setForm((f) => ({ ...f, value: e.target.value }))} className="journal-input w-full" placeholder="Số tài khoản / mã ngân hàng / quốc gia..." />
            </div>
            <div>
              <div className="text-[9px] uppercase tracking-widest2 text-fin-text3 mb-1">Severity</div>
              <select value={form.severity} onChange={(e) => setForm((f) => ({ ...f, severity: e.target.value }))} className="journal-input w-full">
                {["LOW", "MEDIUM", "HIGH", "CRITICAL"].map((s) => <option key={s}>{s}</option>)}
              </select>
            </div>
            <div className="col-span-2">
              <div className="text-[9px] uppercase tracking-widest2 text-fin-text3 mb-1">Reason</div>
              <input value={form.reason} onChange={(e) => setForm((f) => ({ ...f, reason: e.target.value }))} className="journal-input w-full" placeholder="Lý do đưa vào blacklist..." />
            </div>
            <div>
              <div className="text-[9px] uppercase tracking-widest2 text-fin-text3 mb-1">Expires at (tùy chọn)</div>
              <input type="datetime-local" value={form.expires_at} onChange={(e) => setForm((f) => ({ ...f, expires_at: e.target.value }))} className="journal-input w-full" />
            </div>
          </div>
          <div className="flex justify-end gap-2 pt-1">
            <Button variant="secondary" size="sm" onClick={() => { setShowAdd(false); setForm(EMPTY_FORM); }}>Hủy</Button>
            <Button variant="primary" size="sm" onClick={handleAdd} disabled={submitting}>
              {submitting ? "Đang thêm..." : "Thêm vào blacklist"}
            </Button>
          </div>
        </div>
      )}

      {/* Entries list */}
      {loading ? (
        <div className="text-[12px] text-fin-text2 p-4">Đang tải...</div>
      ) : filtered.length === 0 ? (
        <div className="text-center py-6 text-fin-text3 text-[12px]">Không có entry nào</div>
      ) : (
        <div className="space-y-1.5">
          {filtered.map((entry) => (
            <div key={entry.id} className="border border-fin-border rounded bg-fin-bg2 px-3 py-2 space-y-1.5">
              <div className="flex items-start gap-2">
                <ShieldAlert size={12} className="text-fin-red-dk mt-0.5 shrink-0" />
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-[12px] font-medium text-fin-text0 font-mono">{entry.value}</span>
                    <span className={`text-[9px] px-1.5 py-0.5 rounded border ${SEVERITY_STYLE[entry.severity] ?? ""}`}>
                      {entry.severity}
                    </span>
                    <span className="text-[9px] text-fin-text3 border border-fin-border px-1.5 py-0.5 rounded">{entry.list_name}</span>
                    <span className="text-[9px] text-fin-text3">{entry.entry_type}</span>
                  </div>
                  <div className="text-[10px] text-fin-text2 mt-0.5">{entry.reason}</div>
                  <div className="text-[9px] text-fin-text3 mt-0.5">
                    Added by {entry.added_by} · {new Date(entry.added_at).toLocaleDateString("vi-VN")}
                    {entry.expires_at && ` · expires ${new Date(entry.expires_at).toLocaleDateString("vi-VN")}`}
                  </div>
                </div>
                <button
                  title="Vô hiệu hóa entry"
                  className="w-6 h-6 rounded flex items-center justify-center border border-fin-border text-fin-text3 hover:border-fin-red-md/40 hover:text-fin-red-dk shrink-0"
                  onClick={() => setDeactivateReason((prev) => ({ ...prev, [entry.id]: prev[entry.id] ?? "" }))}
                >
                  <ShieldOff size={11} />
                </button>
              </div>

              {/* Deactivate reason input */}
              {deactivateReason[entry.id] !== undefined && (
                <div className="flex gap-2 pt-1">
                  <input
                    autoFocus
                    value={deactivateReason[entry.id]}
                    onChange={(e) => setDeactivateReason((prev) => ({ ...prev, [entry.id]: e.target.value }))}
                    className="journal-input flex-1 text-[10px]"
                    placeholder="Lý do vô hiệu hóa (tối thiểu 5 ký tự)..."
                  />
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => setDeactivateReason((prev) => { const n = { ...prev }; delete n[entry.id]; return n; })}
                  >
                    Hủy
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={deactivatingId === entry.id || (deactivateReason[entry.id] ?? "").length < 5}
                    onClick={() => handleDeactivate(entry.id)}
                    className="border-fin-red-md/40 text-fin-red-dk hover:bg-fin-red-bg"
                  >
                    {deactivatingId === entry.id ? "..." : "Vô hiệu hóa"}
                  </Button>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
