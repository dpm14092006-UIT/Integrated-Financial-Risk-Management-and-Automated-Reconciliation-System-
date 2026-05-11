"use client";

import { useState } from "react";

const RULES = [
  { id: "R-01", name: "Exact match", desc: "Khớp 100% ref + amount + date", active: true, hits: 624, rate: "55%", perf: 98 },
  { id: "R-02", name: "MDR fee 0.5%", desc: "Sai số ≤0.5% · MDR ngân hàng", active: true, hits: 142, rate: "13%", perf: 94 },
  { id: "R-03", name: "SWIFT fee USD", desc: "Phí SWIFT $12–25 · CTB settlement", active: true, hits: 38, rate: "3%", perf: 89 },
  { id: "R-04", name: "T+1 settlement", desc: "VCB credit sáng hôm sau · ngày +1", active: true, hits: 29, rate: "3%", perf: 91 },
  { id: "R-05", name: "Partial amount", desc: "Số tiền bằng 90–99% · flag partial", active: true, hits: 21, rate: "2%", perf: 76 },
  { id: "R-06", name: "Currency convert", desc: "USD→VND tỷ giá ±2% tolerance", active: true, hits: 18, rate: "2%", perf: 82 },
  { id: "R-07", name: "Ref fuzzy match", desc: "Levenshtein ≤2 ký tự", active: false, hits: 8, rate: "1%", perf: 63 },
  { id: "R-08", name: "MoMo webhook", desc: "match_id từ MoMo callback payload", active: true, hits: 156, rate: "14%", perf: 99 },
  { id: "R-09", name: "Binance TXID", desc: "on-chain TXID match TRC20/ERC20", active: true, hits: 57, rate: "5%", perf: 97 },
  { id: "R-10", name: "ML tolerance XGB", desc: "XGBoost score ≥0.85 · auto-accept", active: true, hits: 14, rate: "1%", perf: 91 },
  { id: "R-11", name: "Many-to-one recon", desc: "Subset-sum: n txn → 1 statement", active: true, hits: 7, rate: "1%", perf: 85 },
  { id: "R-12", name: "Chargeback match", desc: "Match dispute ID với original", active: true, hits: 3, rate: "0%", perf: 100 },
];

const DSL_EXAMPLE = `RULE R-02 "MDR fee 0.5%"
  MATCH WHEN:
    amount_diff_pct <= 0.005
    AND bank IN ["VCB", "CTB"]
    AND direction = "DEBIT"
    AND description CONTAINS_ANY ["PHI", "FEE", "MDR"]
  SCORE: 0.94
  ACTION: ACCEPT_PARTIAL
    reason = "MDR fee adjustment"
    post_to_gl = true
    gl_account = "6111"
END`;

export default function RulesPage() {
  const [selectedRule, setSelectedRule] = useState(RULES[1]);
  const [editMode, setEditMode] = useState(false);
  const [dsl, setDsl] = useState(DSL_EXAMPLE);

  return (
    <>
      {/* page header */}
      <div className="ph">
        <div>
          <div className="ph-title">Bộ luật khớp · {RULES.filter((r) => r.active).length} đang hoạt động</div>
          <div className="ph-sub">DSL rule engine · Thứ tự ưu tiên từ R-01 · Chỉnh sửa yêu cầu role Accountant Lead</div>
        </div>
        <div className="ph-act">
          <div className="seg">
            <div className="seg-i on">Tất cả</div>
            <div className="seg-i">Đang bật</div>
            <div className="seg-i">Đã tắt</div>
          </div>
          <button className="bt blue">+ Thêm luật</button>
          <button className="bt dark">▶ Test on dataset</button>
        </div>
      </div>

      <div style={{ flex: 1, overflow: "hidden", padding: 14, display: "grid", gridTemplateColumns: "minmax(0, 1.5fr) minmax(0, 1fr)", gap: 12, minHeight: 0 }}>

        {/* LEFT — rules list */}
        <div className="pn" style={{ minWidth: 0 }}>
          <div className="pn-h">
            <div className="pn-t">Danh sách luật · thứ tự ưu tiên</div>
            <span className="pn-st">{RULES.length} luật · {RULES.filter((r) => r.active).length} active</span>
          </div>
          <div className="pn-b">
            <div className="w-full overflow-x-auto">
              <table className="tb-tbl min-w-full">
            <thead>
              <tr>
                <th>ID</th>
                <th>Tên luật</th>
                <th className="num">Hits</th>
                <th className="num">Tỷ lệ</th>
                <th className="num">Hiệu suất</th>
                <th style={{ whiteSpace: "nowrap", minWidth: 100 }}>Status</th>
                <th>Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {RULES.map((rule) => (
                <tr
                  key={rule.id}
                  className={selectedRule.id === rule.id ? "sel" : ""}
                  style={{ cursor: "pointer" }}
                  onClick={() => setSelectedRule(rule)}
                >
                  <td className="ref">{rule.id}</td>
                  <td>
                    <div style={{ fontSize: 11, fontWeight: 500, color: "var(--t0)" }}>{rule.name}</div>
                    <div style={{ fontSize: 9.5, color: "var(--t3)" }}>{rule.desc}</div>
                  </td>
                  <td className="num mnum">{rule.hits.toLocaleString()}</td>
                  <td className="num mnum">{rule.rate}</td>
                  <td className="num">
                    <div style={{ display: "flex", alignItems: "center", gap: 6, justifyContent: "flex-end" }}>
                      <div className="mb-bar" style={{ width: 48 }}>
                        <div className="mb-fill" style={{ width: rule.perf + "%", background: rule.perf >= 90 ? "var(--green)" : rule.perf >= 75 ? "var(--amber)" : "var(--red)" }} />
                      </div>
                      <span className="mnum" style={{ fontSize: 10, minWidth: 30 }}>{rule.perf}%</span>
                    </div>
                  </td>
                  <td style={{ whiteSpace: "nowrap", minWidth: 100, paddingRight: 16 }}>
                    <span className={`chip ${rule.active ? "m" : "d"}`} style={{ width: "max-content", padding: "4px 12px" }}>
                      {rule.active ? "ACTIVE" : "OFF"}
                    </span>
                  </td>
                  <td>
                    <button className="bt xs ghost" onClick={(e) => { e.stopPropagation(); setSelectedRule(rule); setEditMode(true); }}>
                      Sửa
                    </button>
                  </td>
                </tr>
              ))}
              </tbody>
              </table>
            </div>
          </div>
        </div>

        {/* RIGHT — rule editor */}
        <div className="c gap-3">
          {/* rule info */}
          <div className="pn">
            <div className="pn-h">
              <div className="pn-t">{selectedRule.id} · {selectedRule.name}</div>
              <span className={"pn-tag " + (selectedRule.active ? "live" : "warn")}>{selectedRule.active ? "ACTIVE" : "DISABLED"}</span>
              <div className="pn-act">
                <button className="bt xs ghost" onClick={() => setEditMode(!editMode)}>
                  {editMode ? "✕ Hủy" : "✎ Chỉnh sửa"}
                </button>
                {editMode && <button className="bt xs green">💾 Lưu</button>}
              </div>
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(3,1fr)", gap: 1, background: "var(--border)" }}>
              <StatBox l="Total hits" v={selectedRule.hits.toLocaleString()} />
              <StatBox l="Match rate" v={selectedRule.rate} tone="green" />
              <StatBox l="Accuracy" v={selectedRule.perf + "%"} tone={selectedRule.perf >= 90 ? "green" : "amber"} />
            </div>
          </div>

          {/* DSL editor */}
          <div className="pn" style={{ flex: 1 }}>
            <div className="pn-h">
              <div className="pn-t">DSL Rule Definition</div>
              <span className="pn-st">YAML-like DSL · version 2.1</span>
              <div className="pn-act">
                <button className="bt xs ghost">⎙ Copy</button>
                <button className="bt xs">▶ Test</button>
              </div>
            </div>
            <div style={{ flex: 1, overflow: "hidden", display: "flex", flexDirection: "column" }}>
              {editMode ? (
                <textarea
                  value={dsl}
                  onChange={(e) => setDsl(e.target.value)}
                  style={{
                    flex: 1,
                    padding: 14,
                    fontFamily: "var(--mono)",
                    fontSize: 11.5,
                    lineHeight: 1.7,
                    background: "#0b1220",
                    color: "#e8f0f8",
                    border: "none",
                    outline: "none",
                    resize: "none",
                    minHeight: 220,
                  }}
                />
              ) : (
                <pre style={{
                  padding: 14,
                  fontFamily: "var(--mono)",
                  fontSize: 11.5,
                  lineHeight: 1.7,
                  background: "#0b1220",
                  color: "#e8f0f8",
                  margin: 0,
                  overflow: "auto",
                  flex: 1,
                }}>
                  <DslHighlight code={dsl} />
                </pre>
              )}
            </div>
          </div>

          {/* change history */}
          <div className="pn">
            <div className="pn-h"><div className="pn-t">Lịch sử thay đổi</div></div>
            <div className="tl" style={{ padding: "12px 14px 12px 36px" }}>
              <div className="tl-row">
                <div className="tl-time">15/01/2024 · 09:15</div>
                <div className="tl-msg"><b>NT</b> cập nhật threshold từ 0.008 → 0.005</div>
                <div className="tl-by">Lý do: tỷ lệ false positive cao tuần trước</div>
              </div>
              <div className="tl-row gray">
                <div className="tl-time">08/01/2024 · 14:22</div>
                <div className="tl-msg"><b>HM</b> thêm điều kiện bank IN [&quot;VCB&quot;,&quot;CTB&quot;]</div>
              </div>
            </div>
          </div>
        </div>

      </div>
    </>
  );
}

function StatBox({ l, v, tone }: { l: string; v: string; tone?: string }) {
  const c = tone === "green" ? "var(--green-d)" : tone === "amber" ? "var(--amber-d)" : "var(--t0)";
  return (
    <div style={{ background: "var(--bg1)", padding: "12px 14px" }}>
      <div className="tiny">{l}</div>
      <div style={{ fontFamily: "var(--display)", fontSize: 22, fontWeight: 600, color: c, marginTop: 5, lineHeight: 1 }}>{v}</div>
    </div>
  );
}

function DslHighlight({ code }: { code: string }) {
  const lines = code.split("\n");
  return (
    <>
      {lines.map((line, i) => {
        let color = "#e8f0f8";
        if (line.startsWith("RULE") || line.startsWith("END")) color = "#1e90ff";
        else if (line.trim().startsWith("MATCH") || line.trim().startsWith("SCORE") || line.trim().startsWith("ACTION")) color = "#00d4a8";
        else if (line.includes('"')) color = "#f5a623";
        else if (line.trim().startsWith("AND") || line.trim().startsWith("OR")) color = "#9dc1e5";
        return (
          <span key={i} style={{ color, display: "block" }}>{line || " "}</span>
        );
      })}
    </>
  );
}
