"use client";

import { useState } from "react";

const INTERNAL_ROWS = [
  { ref: "FT24015001", date: "15/01", amt: "₫50.000.000", desc: "PAYOUT ABC CO" },
  { ref: "FT24015005", date: "15/01", amt: "₫8.900.000",  desc: "PHI DICH VU 01" },
  { ref: "FT24015008", date: "15/01", amt: "₫14.300.000", desc: "TRA LƯƠNG MAI ANH" },
  { ref: "FT24015011", date: "15/01", amt: "₫6.500.000",  desc: "HOÀN THUẾ GTGT" },
  { ref: "FT24015014", date: "14/01", amt: "₫27.200.000", desc: "NHA CUNG CAP CTY X" },
  { ref: "FT24015017", date: "14/01", amt: "₫3.400.000",  desc: "PHI VAN CHUYEN T1" },
  { ref: "FT24015022", date: "13/01", amt: "₫11.250.000", desc: "BAO HIEM XA HOI" },
  { ref: "FT24015028", date: "13/01", amt: "₫920.000",    desc: "DIEN NUOC VP HCM" },
];

const BANK_ROWS = [
  { ref: "VCB-7782", date: "15/01", amt: "₫35.700.000", desc: "CTY ABC · LƯƠNG TT 1/2" },
  { ref: "VCB-7783", date: "15/01", amt: "₫14.300.000", desc: "CTY ABC · LƯƠNG TT 2/2" },
  { ref: "VCB-7790", date: "15/01", amt: "₫2.700.000",  desc: "HOÀN THUẾ KBNN HCM" },
  { ref: "CTB-9001", date: "14/01", amt: "$22.000,00",   desc: "INTL SETT REF 882" },
  { ref: "VCB-7795", date: "14/01", amt: "₫920.000",    desc: "EVN HCMC THANG 12" },
  { ref: "BNB-5510", date: "15/01", amt: "420 USDT",    desc: "WITHDRAW TRC20" },
  { ref: "VCB-7801", date: "13/01", amt: "₫3.400.000",  desc: "GHN SHIP BATCH 12" },
];

export default function ManualMatchPage() {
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

  const pickedA = INTERNAL_ROWS.filter(r => selA.has(r.ref));
  const pickedB = BANK_ROWS.filter(r => selB.has(r.ref));
  const delta = selA.size > 0 && selB.size > 0 && pickedA.length === 1 && pickedB.length === 2 ? "₫0" : null;
  const canPost = delta === "₫0";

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
            onClick={() => canPost && setPosted(true)}
          >
            {posted ? "✓ Đã post" : canPost ? `✓ Post match (${pickedA.length}↔${pickedB.length})` : "✓ Post match (Δ ≠ 0)"}
          </button>
        </div>
      </div>

      {/* 3-pane */}
      <div style={{ flex: 1, overflow: "hidden", display: "grid", gridTemplateColumns: "1fr 300px 1fr", gap: 1, background: "var(--border)" }}>

        {/* LEFT — Sổ nội bộ */}
        <TxnPane
          title="A · Sổ nội bộ"
          count="142 unmatched"
          rows={INTERNAL_ROWS}
          selected={selA}
          onToggle={toggleA}
        />

        {/* MIDDLE — Match builder */}
        <div style={{ background: "var(--bg1)", display: "flex", flexDirection: "column", overflow: "hidden" }}>
          <div className="pn-h" style={{ background: "var(--bg2)" }}>
            <div className="pn-t">⇄ Vị trí khớp</div>
            <span className="pn-st">drag-and-drop</span>
          </div>
          <div style={{ flex: 1, padding: 14, overflowY: "auto", display: "flex", flexDirection: "column", gap: 10 }}>

            <SideTotal side="A" label="Sổ nội bộ" amt={pickedA.length > 0 ? pickedA[0].amt : "—"} count={`${pickedA.length} dòng`} tone="blue" />

            <div className="pn" style={{ background: "var(--bg2)" }}>
              <div style={{ padding: "10px 12px" }}>
                <div className="tiny" style={{ marginBottom: 6 }}>SLOT A · ĐÃ CHỌN</div>
                {pickedA.length === 0 ? (
                  <div style={{ fontSize: 10.5, color: "var(--t3)", padding: "6px 0" }}>← Chọn từ sổ nội bộ</div>
                ) : pickedA.map(r => (
                  <PickedRow key={r.ref} txnRef={r.ref} amt={r.amt} onRemove={() => removeA(r.ref)} />
                ))}
              </div>
            </div>

            <div style={{ textAlign: "center", padding: "4px 0", fontSize: 14, color: "var(--t3)" }}>↕</div>

            <div className="pn" style={{ background: "var(--bg2)" }}>
              <div style={{ padding: "10px 12px" }}>
                <div className="tiny" style={{ marginBottom: 6 }}>SLOT B · {pickedB.length} DÒNG SAO KÊ</div>
                {pickedB.length === 0 ? (
                  <div style={{ fontSize: 10.5, color: "var(--t3)", padding: "6px 0" }}>→ Chọn từ sao kê ngân hàng</div>
                ) : pickedB.map(r => (
                  <PickedRow key={r.ref} txnRef={r.ref} amt={r.amt} sub={`VCB · ${r.date}`} onRemove={() => removeB(r.ref)} />
                ))}
              </div>
            </div>

            <SideTotal side="B" label="Sao kê VCB" amt={pickedB.length > 0 ? pickedB[0].amt : "—"} count={`${pickedB.length} dòng`} tone="green" />

            {/* Delta */}
            <div className="pn" style={{
              borderColor: canPost ? "var(--green-line)" : "var(--border)",
              background: canPost ? "var(--green-bg)" : "var(--bg2)",
            }}>
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "12px 14px" }}>
                <span style={{ fontSize: 10.5, color: canPost ? "var(--green-d)" : "var(--t2)", fontWeight: 500, letterSpacing: ".06em" }}>Δ CHÊNH LỆCH</span>
                <span style={{ fontFamily: "var(--display)", fontSize: 18, fontWeight: 600, color: canPost ? "var(--green-d)" : "var(--amber-d)" }}>
                  {delta ?? (selA.size === 0 || selB.size === 0 ? "—" : "≠ 0")}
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
              onClick={() => canPost && setPosted(true)}
            >
              {posted ? "✓ Đã post thành công" : `✓ Post match · ${pickedA.length}↔${pickedB.length}`}
            </button>
          </div>
        </div>

        {/* RIGHT — Sao kê ngân hàng */}
        <TxnPane
          title="B · Sao kê ngân hàng"
          count="23 unmatched"
          rows={BANK_ROWS}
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
  rows: { ref: string; date: string; amt: string; desc: string }[];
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
        {rows.map((r) => (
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
            <div style={{ fontSize: 11, fontWeight: 500, color: "var(--t0)", textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{r.amt}</div>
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
    <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "10px 12px", borderRadius: 3, background: "var(--bg1)", border: `1px solid ${b}` }}>
      <div style={{ width: 24, height: 24, borderRadius: 3, background: c, color: "#fff", display: "flex", alignItems: "center", justifyContent: "center", fontSize: 11, fontWeight: 600 }}>{side}</div>
      <div style={{ flex: 1 }}>
        <div className="tiny">{label}</div>
        <div style={{ fontVariantNumeric: "tabular-nums", fontSize: 13, fontWeight: 600, color: c }}>{amt}</div>
      </div>
      <div style={{ fontSize: 9.5, color: "var(--t3)" }}>{count}</div>
    </div>
  );
}

function PickedRow({ txnRef, amt, sub, onRemove }: { txnRef: string; amt: string; sub?: string; onRemove: () => void }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 6, padding: "7px 0", borderBottom: "1px dashed var(--border)" }}>
      <span className="ref" style={{ fontSize: 10.5 }}>{txnRef}</span>
      {sub && <span style={{ fontSize: 9.5, color: "var(--t3)" }}>{sub}</span>}
      <span style={{ marginLeft: "auto", fontSize: 11, fontWeight: 500, color: "var(--t0)", fontVariantNumeric: "tabular-nums" }}>{amt}</span>
      <button onClick={onRemove} className="bt xs ghost" style={{ width: 18, height: 18, padding: 0, justifyContent: "center", fontSize: 11 }}>×</button>
    </div>
  );
}
