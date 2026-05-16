"use client";

import { useEffect, useMemo, useState } from "react";
import { RefreshCw, ScrollText, Search } from "lucide-react";

type AuditRow = {
  id: string;
  entity_type: string;
  entity_id: string;
  action: string;
  performed_by: string;
  performed_at: string;
  field_name?: string | null;
  old_value?: string | null;
  new_value?: string | null;
  reason?: string | null;
  ip_address?: string | null;
};

function fmtDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("vi-VN");
}

export default function AuditLogPage() {
  const [rows, setRows] = useState<AuditRow[]>([]);
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await fetch("/api/v1/audit-trail?limit=300", { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      setRows((await response.json()) as AuditRow[]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không tải được audit trail");
      setRows([]);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return rows;
    return rows.filter((row) =>
      [row.entity_type, row.entity_id, row.action, row.performed_by, row.reason, row.field_name]
        .some((value) => String(value ?? "").toLowerCase().includes(needle)),
    );
  }, [query, rows]);

  const actionCount = useMemo(() => new Set(rows.map((row) => row.action)).size, [rows]);

  return (
    <>
      <div className="px-5 pt-4 pb-3 border-b border-cfo-border flex items-center gap-3 flex-shrink-0">
        <ScrollText size={18} className="text-cfo-blue" />
        <div>
          <div className="font-display text-[16px] font-medium text-cfo-text0">Audit Log</div>
          <div className="text-[11px] text-cfo-text2 mt-0.5">Nhật ký bất biến cho thao tác tài chính, review, import và scoring</div>
        </div>
        <button className="ml-auto rounded border border-cfo-border px-3 py-2 text-[11px] text-cfo-text0 hover:bg-cfo-bg2 disabled:opacity-50" onClick={() => void load()} disabled={loading}>
          <RefreshCw size={13} className={loading ? "animate-spin" : ""} /> Refresh
        </button>
      </div>

      <div className="px-5 py-4 flex-1 overflow-auto grid gap-3.5">
        {error ? <div className="rounded border border-cfo-red/40 bg-cfo-red-dim px-3 py-2 text-[12px] text-cfo-red">Lỗi kết nối: {error}</div> : null}

        <div className="grid grid-cols-3 gap-3">
          <Metric label="Audit rows loaded" value={rows.length} />
          <Metric label="Action types" value={actionCount} />
          <Metric label="Visible after filter" value={filtered.length} />
        </div>

        <section className="rounded border border-cfo-border bg-cfo-bg1 overflow-hidden">
          <div className="px-4 py-3 border-b border-cfo-border flex items-center gap-3">
            <div className="font-display text-[13px] font-medium text-cfo-text0">Tra cứu audit trail</div>
            <div className="ml-auto flex items-center gap-2 rounded border border-cfo-border bg-cfo-bg0 px-3 py-1.5">
              <Search size={13} className="text-cfo-text2" />
              <input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Tìm action, user, entity..."
                className="w-[260px] bg-transparent text-[11px] text-cfo-text0 outline-none placeholder:text-cfo-text2"
              />
            </div>
          </div>
          <div className="max-h-[calc(100vh-330px)] overflow-auto">
            <table className="w-full text-[11px]">
              <thead className="sticky top-0 bg-cfo-bg0 z-[1]">
                <tr>
                  <th className="tbl-head text-cfo-text2">Time</th>
                  <th className="tbl-head text-cfo-text2">Action</th>
                  <th className="tbl-head text-cfo-text2">Entity</th>
                  <th className="tbl-head text-cfo-text2">User</th>
                  <th className="tbl-head text-cfo-text2">Field</th>
                  <th className="tbl-head text-cfo-text2">Change</th>
                  <th className="tbl-head text-cfo-text2">Reason</th>
                </tr>
              </thead>
              <tbody>
                {filtered.length === 0 ? (
                  <tr><td colSpan={7} className="py-10 text-center text-cfo-text2">Không có audit row phù hợp</td></tr>
                ) : filtered.map((row) => (
                  <tr key={row.id} className="border-t border-cfo-border hover:bg-cfo-bg2 align-top">
                    <td className="tbl-cell text-cfo-text2 whitespace-nowrap">{fmtDate(row.performed_at)}</td>
                    <td className="tbl-cell"><span className="rounded border border-cfo-blue/30 bg-cfo-blue-dim px-2 py-1 text-[10px] text-cfo-blue">{row.action}</span></td>
                    <td className="tbl-cell text-cfo-text0">{row.entity_type}<div className="text-cfo-text2">{row.entity_id.slice(0, 18)}</div></td>
                    <td className="tbl-cell text-cfo-text1">{row.performed_by}</td>
                    <td className="tbl-cell text-cfo-text2">{row.field_name ?? "—"}</td>
                    <td className="tbl-cell text-cfo-text2">{row.old_value ?? "—"} → <span className="text-cfo-text0">{row.new_value ?? "—"}</span></td>
                    <td className="tbl-cell text-cfo-text2 max-w-[360px]">{row.reason ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </>
  );
}

function Metric({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded border border-cfo-border bg-cfo-bg1 px-4 py-3">
      <div className="text-[10px] uppercase tracking-wide text-cfo-text2">{label}</div>
      <div className="mt-2 font-display text-[24px] font-semibold text-cfo-text0">{new Intl.NumberFormat("vi-VN").format(value)}</div>
    </div>
  );
}
