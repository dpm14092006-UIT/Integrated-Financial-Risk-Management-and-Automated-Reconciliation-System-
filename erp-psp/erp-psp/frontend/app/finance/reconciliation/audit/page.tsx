"use client";

import React from "react";

export default function AuditPage() {
  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%", overflow: "hidden" }}>
      {/* Page header */}
      <div className="ph">
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <button className="bt xs ghost" style={{ width: 28, height: 28, padding: 0, justifyContent: "center", fontSize: 14 }}>‹</button>
          <div>
            <div className="ph-title">Audit · JV-2401-883 · partial accept</div>
            <div className="ph-sub">FT24015002 · Bút toán đã post · không thể chỉnh sửa · chỉ có thể đảo bút toán (reversal entry)</div>
          </div>
        </div>
        <div className="ph-act">
          <button className="bt"><span style={{ fontSize: 13 }}>⎙</span> Xuất PDF có chữ ký</button>
          <button className="bt amber">⟲ Đảo bút toán</button>
        </div>
      </div>

      {/* Body */}
      <div style={{ flex: 1, overflow: "auto", padding: 16, display: "grid", gridTemplateColumns: "1fr 380px", gap: 14 }}>

        {/* LEFT */}
        <div style={{ display: "flex", flexDirection: "column", gap: 12, minWidth: 0 }}>

          {/* Journal */}
          <div className="pn">
            <div className="pn-h">
              <div className="pn-t">Bút toán đã post</div>
              <span className="pn-tag info">PERIOD 01/2024</span>
              <span className="pn-st">posted 09:38:14</span>
            </div>
            <table className="tb-tbl">
              <thead>
                <tr><th>#</th><th>Account</th><th>Tên TK</th><th>Memo</th><th className="num">DR</th><th className="num">CR</th></tr>
              </thead>
              <tbody>
                <tr>
                  <td className="muted">1</td>
                  <td className="ref">6111</td>
                  <td>Chi phí phí ngân hàng</td>
                  <td className="muted">VCB MDR 0.5% · FT24015002</td>
                  <td className="num" style={{ fontVariantNumeric: "tabular-nums", color: "var(--t0)", fontWeight: 500 }}>₫62.500</td>
                  <td className="num">—</td>
                </tr>
                <tr>
                  <td className="muted">2</td>
                  <td className="ref">1121</td>
                  <td>VCB VND · 1900...7766</td>
                  <td className="muted">Reconcile · partial</td>
                  <td className="num">—</td>
                  <td className="num" style={{ fontVariantNumeric: "tabular-nums", color: "var(--t0)", fontWeight: 500 }}>₫62.500</td>
                </tr>
                <tr style={{ borderTop: "2px solid var(--border)" }}>
                  <td colSpan={4} style={{ textAlign: "right", fontWeight: 600, fontSize: 11 }}>Tổng:</td>
                  <td className="num" style={{ fontVariantNumeric: "tabular-nums", fontWeight: 600 }}>₫62.500</td>
                  <td className="num" style={{ fontVariantNumeric: "tabular-nums", fontWeight: 600 }}>₫62.500</td>
                </tr>
              </tbody>
            </table>
          </div>

          {/* Timeline */}
          <div className="pn">
            <div className="pn-h">
              <div className="pn-t">Toàn bộ vòng đời</div>
              <span className="pn-st">audit chain · 11 sự kiện</span>
            </div>
            <div style={{ padding: 14 }} className="tl">
              <TlRow time="15/01 · 09:38:14 ICT" msg={<>JV-2401-883 <b>posted</b> tới GL · period 01/2024 đã đóng tạm</>} by="by NT · IP 10.18.4.22 · device-fp ad88c1" />
              <TlRow time="15/01 · 09:38:09" msg={<>User <b>NT</b> nhấn <b>Chấp nhận</b> trên match-detail FT24015002</>} />
              <TlRow time="15/01 · 09:37:55" msg="NT mở case · session sess-c41a" gray />
              <TlRow time="15/01 · 06:04:12" msg="Engine: pair score 98.2 · auto-resolvable" by="recon-engine v3.4 · run #2401-15-1 · rule R-02" gray />
              <TlRow time="15/01 · 06:01:02" msg="Sao kê VCB import · checksum 8821a93c..., uploader=Hoàng Mai" gray />
              <TlRow time="15/01 · 09:14:22" msg="Internal txn FT24015002 tạo qua ERP-API key erp-prod-2024" gray />
            </div>
          </div>

          {/* Hash chain */}
          <div className="pn">
            <div className="pn-h">
              <div className="pn-t">Chain of custody · SHA-256</div>
              <span className="pn-tag info">TAMPER-EVIDENT</span>
            </div>
            <div style={{ padding: 14, display: "flex", flexDirection: "column", gap: 4, fontFamily: "var(--mono)", fontSize: 10 }}>
              <ChainRow label="prev_hash"   value="9c41…ef88a2  (block #4220)" />
              <ChainRow label="event_hash"  value="2a4f8c…d091ee  · JV-2401-883" cur />
              <ChainRow label="next_hash"   value="(chưa đóng block)" mute />
              <ChainRow label="signer"      value="NT · Yubikey 5C · key 04ce…22" />
              <ChainRow label="root_anchor" value="anchored daily 23:59 → BTC/Polygon · last 14/01" />
            </div>
          </div>
        </div>

        {/* RIGHT */}
        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>

          {/* People */}
          <div className="pn">
            <div className="pn-h"><div className="pn-t">Người liên quan</div></div>
            <div style={{ display: "flex", flexDirection: "column" }}>
              <PersonRow ic="NT" name="Nguyễn Thảo" role="Accountant · approved" time="09:38" tone="green" />
              <PersonRow ic="HM" name="Hoàng Mai"   role="Uploader · CSV"        time="09:31" />
              <PersonRow ic="⚙" name="recon-engine" role="System · auto-paired"  time="06:04" tone="blue" />
              <PersonRow ic="LT" name="Lê Tuấn"     role="Reviewer (peer)"       time="—"     mute />
            </div>
          </div>

          {/* Links */}
          <div className="pn">
            <div className="pn-h"><div className="pn-t">Liên kết</div></div>
            <div style={{ padding: 14, display: "flex", flexDirection: "column", gap: 6 }}>
              <LinkRow ic="⊟" label="Match case"   value="FT24015002 ↔ VCB-882001" />
              <LinkRow ic="↥" label="Sao kê gốc"   value="VCB_15012024.csv · row 17" />
              <LinkRow ic="⌬" label="Run cha"       value="Run #2401-15-1" />
              <LinkRow ic="⚙" label="Rule áp dụng"  value="R-02 · MDR 0.5%" />
              <LinkRow ic="⎙" label="Chứng từ"      value="HD_ABC_2304.pdf" />
            </div>
          </div>

          {/* Compliance */}
          <div className="pn">
            <div className="pn-h"><div className="pn-t">Tuân thủ</div></div>
            <div style={{ padding: 14, display: "flex", flexDirection: "column", gap: 2, fontSize: 10.5 }}>
              <ComplyRow label="Thông tư 200/2014/TT-BTC" ok />
              <ComplyRow label="IFRS 9 · classification"  ok />
              <ComplyRow label="SOX 404 · trail complete"  ok />
              <ComplyRow label="GDPR · PII redact"         ok />
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

function TlRow({ time, msg, by, gray }: { time: string; msg: React.ReactNode; by?: string; gray?: boolean }) {
  return (
    <div className={"tl-row" + (gray ? " gray" : "")}>
      <div className="tl-time">{time}</div>
      <div className="tl-msg">{msg}</div>
      {by && <div className="tl-by">{by}</div>}
    </div>
  );
}

function ChainRow({ label, value, cur, mute }: { label: string; value: string; cur?: boolean; mute?: boolean }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "7px 10px", background: cur ? "var(--bg2)" : "transparent", borderRadius: 3 }}>
      <span className="tiny" style={{ width: 90, flexShrink: 0 }}>{label}</span>
      <span style={{ color: cur ? "var(--t0)" : mute ? "var(--t3)" : "var(--t1)", fontWeight: cur ? 600 : 400, fontSize: 10.5, overflow: "hidden", textOverflow: "ellipsis" }}>{value}</span>
      {cur && <span className="chip m" style={{ marginLeft: "auto", flexShrink: 0 }}>CURRENT</span>}
    </div>
  );
}

function PersonRow({ ic, name, role, time, tone, mute }: { ic: string; name: string; role: string; time: string; tone?: string; mute?: boolean }) {
  const bg = tone === "green" ? "var(--green-bg)" : tone === "blue" ? "var(--blue-bg)" : "var(--bg2)";
  const c  = tone === "green" ? "var(--green-d)" : tone === "blue" ? "var(--blue-d)"  : "var(--t1)";
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "10px 14px", borderBottom: "1px solid var(--border)", opacity: mute ? 0.55 : 1 }}>
      <div style={{ width: 30, height: 30, borderRadius: "50%", background: bg, color: c, display: "flex", alignItems: "center", justifyContent: "center", fontSize: 11, fontWeight: 600 }}>{ic}</div>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ fontSize: 11, fontWeight: 500, color: "var(--t0)" }}>{name}</div>
        <div style={{ fontSize: 9.5, color: "var(--t2)" }}>{role}</div>
      </div>
      <div style={{ fontSize: 9.5, color: "var(--t3)", fontVariantNumeric: "tabular-nums" }}>{time}</div>
    </div>
  );
}

function LinkRow({ ic, label, value }: { ic: string; label: string; value: string }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "8px 10px", borderRadius: 3, background: "var(--bg2)", cursor: "pointer" }}>
      <span style={{ fontSize: 13, color: "var(--blue-d)" }}>{ic}</span>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div className="tiny">{label}</div>
        <div style={{ fontSize: 10.5, color: "var(--t0)", fontWeight: 500, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{value}</div>
      </div>
      <span style={{ color: "var(--t3)" }}>›</span>
    </div>
  );
}

function ComplyRow({ label, ok }: { label: string; ok?: boolean }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 8, padding: "6px 0" }}>
      <span style={{ width: 16, height: 16, borderRadius: "50%", background: ok ? "var(--green)" : "var(--bg2)", color: "#fff", display: "inline-flex", alignItems: "center", justifyContent: "center", fontSize: 10, fontWeight: 600 }}>{ok ? "✓" : "?"}</span>
      <span style={{ color: "var(--t1)" }}>{label}</span>
      <span style={{ marginLeft: "auto", fontSize: 9.5, color: "var(--green-d)", fontWeight: 500 }}>{ok ? "PASS" : ""}</span>
    </div>
  );
}
