"use client";

import { useState } from "react";

type MatchRow = { ref: string; date: string; amount: number; currency: "VND" | "USD" | "USDT"; desc: string };

const INTERNAL_ROWS: MatchRow[] = [
  { ref: "FT24015001", date: "15/01", amount: 50_000_000, currency: "VND", desc: "PAYOUT ABC CO" },
  { ref: "FT24015005", date: "15/01", amount: 8_900_000, currency: "VND", desc: "PHI DICH VU 01" },
  { ref: "FT24015008", date: "15/01", amount: 14_300_000, currency: "VND", desc: "TRA LƯƠNG MAI ANH" },
  { ref: "FT24015011", date: "15/01", amount: 6_500_000, currency: "VND", desc: "HOÀN THUẾ GTGT" },
  { ref: "FT24015014", date: "14/01", amount: 27_200_000, currency: "VND", desc: "NHA CUNG CAP CTY X" },
  { ref: "FT24015017", date: "14/01", amount: 3_400_000, currency: "VND", desc: "PHI VAN CHUYEN T1" },
  { ref: "FT24015022", date: "13/01", amount: 11_250_000, currency: "VND", desc: "BAO HIEM XA HOI" },
  { ref: "FT24015028", date: "13/01", amount: 920_000, currency: "VND", desc: "DIEN NUOC VP HCM" },
];

const BANK_ROWS: MatchRow[] = [
  { ref: "VCB-7782", date: "15/01", amount: 35_700_000, currency: "VND", desc: "CTY ABC · LƯƠNG TT 1/2" },
  { ref: "VCB-7783", date: "15/01", amount: 14_300_000, currency: "VND", desc: "CTY ABC · LƯƠNG TT 2/2" },
  { ref: "VCB-7790", date: "15/01", amount: 2_700_000, currency: "VND", desc: "HOÀN THUẾ KBNN HCM" },
  { ref: "CTB-9001", date: "14/01", amount: 22_000, currency: "USD", desc: "INTL SETT REF 882" },
  { ref: "VCB-7795", date: "14/01", amount: 920_000, currency: "VND", desc: "EVN HCMC THANG 12" },
  { ref: "BNB-5510", date: "15/01", amount: 420, currency: "USDT", desc: "WITHDRAW TRC20" },
  { ref: "VCB-7801", date: "13/01", amount: 3_400_000, currency: "VND", desc: "GHN SHIP BATCH 12" },
];

export default function ManualMatchPage() {
  const [internalRows, setInternalRows] = useState(INTERNAL_ROWS);
  const [bankRows, setBankRows] = useState(BANK_ROWS);
  const [selA, setSelA] = useState<Set<string>>(new Set(["FT24015001"]));
  const [selB, setSelB] = useState<Set<string>>(new Set(["VCB-7782", "VCB-7783"]));
  const [reason, setReason] = useState("Split payment · 1 chuyển khoản chia 2 đợt");
  const [note, setNote] = useState("VCB chia thành 2 lệnh do giới hạn 35M/lệnh. Đối soát thủ công theo HD-ABC-2304.");
  const [posted, setPosted] = useState(false);

  const toggleA = (ref: string) => {
    const s = new Set(selA);
    s.has(ref) ? s.delete(ref) : s.add(ref);
    setSelA(s);
  };
  const toggleB = (ref: string) => {
    const s = new Set(selB);
    s.has(ref) ? s.delete(ref) : s.add(ref);
    setSelB(s);
  };
  const removeA = (ref: string) => { const s = new Set(selA); s.delete(ref); setSelA(s); };
  const removeB = (ref: string) => { const s = new Set(selB); s.delete(ref); setSelB(s); };

  const pickedA = internalRows.filter(r => selA.has(r.ref));
  const pickedB = bankRows.filter(r => selB.has(r.ref));
  const currency = pickedA[0]?.currency ?? pickedB[0]?.currency ?? "VND";
  const totalA = sumComparable(pickedA, currency);
  const totalB = sumComparable(pickedB, currency);
  const deltaValue = totalA - totalB;
  const hasSameCurrency = [...pickedA, ...pickedB].every((row) => row.currency === currency);
  const canPost = pickedA.length > 0 && pickedB.length > 0 && hasSameCurrency && Math.abs(deltaValue) < 0.01;
  const delta = pickedA.length === 0 || pickedB.length === 0 || !hasSameCurrency ? null : formatAmount(Math.abs(deltaValue), currency);

  const postMatch = () => {
    if (!canPost) return;
    setInternalRows((rows) => rows.filter((row) => !selA.has(row.ref)));
    setBankRows((rows) => rows.filter((row) => !selB.has(row.ref)));
    setSelA(new Set());
    setSelB(new Set());
    setPosted(true);
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%", overflow: "hidden" }}>
      {/* Page header */}
      <div className="ph">
        <div>
          <div className="ph-title">Khớp thủ công · ghép nhiều ↔ nhiều</div>
          <div className="ph-sub">Cho phép 1↔1 · 1↔n · n↔n. Tổng debit = tổng credit để post được. Lệch sẽ tạo bút toán phụ.</div>
        </div>
        <div className="ph-act">
          <button className="bt ghost">Hủy</button>
          <button className="bt">Lưu nháp</button>
          <button
            className="bt dark"
            disabled={!canPost}
            style={{ opacity: canPost ? 1 : 0.5 }}
            onClick={postMatch}
          >
            {posted ? "✓ Đã post" : canPost ? `✓ Post match (${pickedA.length}↔${pickedB.length})` : "✓ Post match (Δ ≠ 0)"}
          </button>
        </div>
      </div>

      {/* 3-pane */}
      <div style={{ flex: 1, overflow: "hidden", display: "grid", gridTemplateColumns: "minmax(320px, 1fr) minmax(340px, 380px) minmax(320px, 1fr)", gap: 1, background: "var(--border)" }}>

        {/* LEFT — Sổ nội bộ */}
        <TxnPane
          title="A · Sổ nội bộ"
          count={`${internalRows.length} unmatched`}
          rows={internalRows}
          selected={selA}
          onToggle={toggleA}
        />

        {/* MIDDLE — Match builder */}
        <div style={{ background: "var(--bg1)", display: "flex", flexDirection: "column", overflow: "hidden" }}>
          <div className="pn-h" style={{ background: "var(--bg2)" }}>
            <div className="pn-t">⇄ Vị trí khớp</div>
            <span className="pn-st">drag-and-drop</span>
          </div>
          <div style={{ flex: 1, padding: 14, overflowY: "auto", display: "flex", flexDirection: "column", gap: 10, minWidth: 0 }}>

            {posted && pickedA.length === 0 && pickedB.length === 0 && (
              <div className="pn" style={{ padding: "10px 12px", color: "var(--green-d)", background: "var(--green-bg)", borderColor: "var(--green-line)", fontSize: 11, lineHeight: 1.45 }}>
                Đã post match. Các dòng vừa khớp đã được loại khỏi danh sách chờ.
              </div>
            )}

            <SideTotal side="A" label="Sổ nội bộ" amt={pickedA.length > 0 ? formatAmount(totalA, currency) : "—"} count={`${pickedA.length} dòng`} tone="blue" />

            <div className="pn" style={{ background: "var(--bg2)", minHeight: 118 }}>
              <div style={{ padding: "12px 12px 10px", display: "flex", minHeight: 0, flexDirection: "column" }}>
                <div className="tiny" style={{ marginBottom: 10, flexShrink: 0 }}>SLOT A · ĐÃ CHỌN</div>
                <div style={{ maxHeight: 132, overflowY: "auto", overflowX: "hidden", paddingRight: 4 }}>
                {pickedA.length === 0 ? (
                  <div style={{ fontSize: 10.5, color: "var(--t3)", padding: "8px 0 10px" }}>← Chọn từ sổ nội bộ</div>
                ) : pickedA.map(r => (
                  <PickedRow key={r.ref} txnRef={r.ref} amt={formatAmount(r.amount, r.currency)} onRemove={() => removeA(r.ref)} />
                ))}
                </div>
              </div>
            </div>

            <div style={{ textAlign: "center", padding: "2px 0", fontSize: 14, lineHeight: "20px", color: "var(--t3)", flexShrink: 0 }}>↕</div>

            <div className="pn" style={{ background: "var(--bg2)", minHeight: 150 }}>
              <div style={{ padding: "12px 12px 10px", display: "flex", minHeight: 0, flexDirection: "column" }}>
                <div className="tiny" style={{ marginBottom: 10, flexShrink: 0 }}>SLOT B · {pickedB.length} DÒNG SAO KÊ</div>
                <div style={{ maxHeight: 156, overflowY: "auto", overflowX: "hidden", paddingRight: 4 }}>
                {pickedB.length === 0 ? (
                  <div style={{ fontSize: 10.5, color: "var(--t3)", padding: "8px 0 10px" }}>→ Chọn từ sao kê ngân hàng</div>
                ) : pickedB.map(r => (
                  <PickedRow key={r.ref} txnRef={r.ref} amt={formatAmount(r.amount, r.currency)} sub={`VCB · ${r.date}`} onRemove={() => removeB(r.ref)} />
                ))}
                </div>
              </div>
            </div>

            <SideTotal side="B" label="Sao kê VCB" amt={pickedB.length > 0 ? formatAmount(totalB, currency) : "—"} count={`${pickedB.length} dòng`} tone="green" />

            {/* Delta */}
            <div className="pn" style={{
              borderColor: canPost ? "var(--green-line)" : "var(--border)",
              background: canPost ? "var(--green-bg)" : "var(--bg2)",
            }}>
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "12px 14px" }}>
                <span style={{ fontSize: 10.5, color: canPost ? "var(--green-d)" : "var(--t2)", fontWeight: 500, letterSpacing: ".06em" }}>Δ CHÊNH LỆCH</span>
                <span style={{ fontFamily: "var(--display)", fontSize: 18, fontWeight: 600, color: canPost ? "var(--green-d)" : "var(--amber-d)" }}>
                  {canPost ? "₫0" : delta ?? (selA.size === 0 || selB.size === 0 ? "—" : "Sai tiền tệ")}
                </span>
              </div>
            </div>

            <div className="fld">
              <div className="fld-l">Lý do khớp</div>
              <select className="fld-i" value={reason} onChange={e => setReason(e.target.value)}>
                <option>Split payment · 1 chuyển khoản chia 2 đợt</option>
                <option>Phí · MDR / SWIFT</option>
                <option>Tỉ giá · FX</option>
                <option>Khác (ghi chú thủ công)</option>
              </select>
            </div>
            <div className="fld">
              <div className="fld-l">Ghi chú audit</div>
              <textarea className="fld-i" rows={3} value={note} onChange={e => setNote(e.target.value)} />
            </div>

            <button
              className="bt green"
              style={{ justifyContent: "center", padding: "10px 12px", opacity: canPost ? 1 : 0.5 }}
              disabled={!canPost}
              onClick={postMatch}
            >
              {posted ? "✓ Đã post thành công" : `✓ Post match · ${pickedA.length}↔${pickedB.length}`}
            </button>
          </div>
        </div>

        {/* RIGHT — Sao kê ngân hàng */}
        <TxnPane
          title="B · Sao kê ngân hàng"
          count={`${bankRows.length} unmatched`}
          rows={bankRows}
          selected={selB}
          onToggle={toggleB}
        />
      </div>
    </div>
  );
}

function TxnPane({
  title, count, rows, selected, onToggle,
}: {
  title: string; count: string;
  rows: MatchRow[];
  selected: Set<string>; onToggle: (ref: string) => void;
}) {
  return (
    <div style={{ background: "var(--bg1)", display: "flex", flexDirection: "column", overflow: "hidden" }}>
      <div className="pn-h">
        <div className="pn-t">{title}</div>
        <span className="pn-st">{count}</span>
        <div className="pn-act">
          <button className="bt xs ghost">Bank ▾</button>
          <button className="bt xs ghost">Ngày ▾</button>
        </div>
      </div>
      <div style={{ display: "flex", padding: "6px 10px", borderBottom: "1px solid var(--border)", background: "var(--bg2)", gap: 6 }}>
        <input className="tb-search" placeholder="Tìm…" style={{ flex: 1 }} />
      </div>
      <div style={{ flex: 1, overflowY: "auto" }}>
        {rows.length === 0 ? (
          <div style={{ padding: "28px 16px", textAlign: "center", color: "var(--t3)", fontSize: 11 }}>
            Không còn dòng chờ khớp trong danh sách này
          </div>
        ) : rows.map((r) => (
          <div
            key={r.ref}
            onClick={() => onToggle(r.ref)}
            style={{
              display: "flex", alignItems: "center", gap: 8,
              padding: "9px 12px", borderBottom: "1px solid var(--border)",
              background: selected.has(r.ref) ? "#fffbea" : "transparent",
              cursor: "pointer",
            }}
          >
            <input type="checkbox" className="chk" checked={selected.has(r.ref)} onChange={() => onToggle(r.ref)} onClick={e => e.stopPropagation()} />
            <span style={{ color: "var(--t3)", fontSize: 11 }}>⋮⋮</span>
            <div style={{ flex: 1, minWidth: 0 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                <span className="ref" style={{ fontSize: 10.5 }}>{r.ref}</span>
                <span style={{ fontSize: 9.5, color: "var(--t3)" }}>{r.date}</span>
              </div>
              <div style={{ fontSize: 10, color: "var(--t2)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{r.desc}</div>
            </div>
            <div style={{ fontSize: 11, fontWeight: 500, color: "var(--t0)", textAlign: "right", fontVariantNumeric: "tabular-nums", flexShrink: 0 }}>{formatAmount(r.amount, r.currency)}</div>
          </div>
        ))}
      </div>
    </div>
  );
}

function SideTotal({ side, label, amt, count, tone }: { side: string; label: string; amt: string; count: string; tone: "blue" | "green" }) {
  const c = tone === "green" ? "var(--green-d)" : "var(--blue-d)";
  const b = tone === "green" ? "var(--green-line)" : "var(--blue-line)";
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 10, minHeight: 72, padding: "12px 14px", borderRadius: 4, background: "var(--bg1)", border: `1px solid ${b}` }}>
      <div style={{ width: 24, height: 24, borderRadius: 3, background: c, color: "#fff", display: "flex", alignItems: "center", justifyContent: "center", fontSize: 11, fontWeight: 600 }}>{side}</div>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div className="tiny">{label}</div>
        <div style={{ fontVariantNumeric: "tabular-nums", fontSize: 13, fontWeight: 600, color: c, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{amt}</div>
      </div>
      <div style={{ fontSize: 9.5, color: "var(--t3)", flexShrink: 0 }}>{count}</div>
    </div>
  );
}

function PickedRow({ txnRef, amt, sub, onRemove }: { txnRef: string; amt: string; sub?: string; onRemove: () => void }) {
  return (
    <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr) auto 22px", alignItems: "center", gap: 8, minHeight: 42, padding: "8px 0", borderBottom: "1px dashed var(--border)" }}>
      <span style={{ minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
        <span className="ref" style={{ fontSize: 10.5 }}>{txnRef}</span>
        {sub && <span style={{ fontSize: 9.5, color: "var(--t3)", marginLeft: 6 }}>{sub}</span>}
      </span>
      <span style={{ fontSize: 11, fontWeight: 500, color: "var(--t0)", fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap" }}>{amt}</span>
      <button onClick={onRemove} className="bt xs ghost" style={{ width: 22, height: 22, minWidth: 22, padding: 0, justifyContent: "center", fontSize: 12, lineHeight: 1 }}>×</button>
    </div>
  );
}

function sumComparable(rows: MatchRow[], currency: MatchRow["currency"]) {
  return rows.reduce((total, row) => total + (row.currency === currency ? row.amount : 0), 0);
}

function formatAmount(value: number, currency: MatchRow["currency"]) {
  if (currency === "USD") {
    return `$${value.toLocaleString("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }
  if (currency === "USDT") {
    return `${value.toLocaleString("vi-VN", { maximumFractionDigits: 6 })} USDT`;
  }
  return `₫${value.toLocaleString("vi-VN")}`;
}
