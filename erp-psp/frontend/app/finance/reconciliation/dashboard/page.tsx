"use client";

import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { reconciliationService } from "../../../../lib/services";
import { formatVND } from "../../../../lib/formatters";

export default function ReconDashboardPage() {
  const router = useRouter();
  const { data: allItems = [] } = useQuery({
    queryKey: ["reconciliation", "ALL"],
    queryFn: () => reconciliationService.listResults({}),
  });

  const counts = useMemo(() => {
    const m = allItems.filter((i) => i.match_type === "MATCHED").length;
    const p = allItems.filter((i) => i.match_type === "PARTIAL").length;
    const u = allItems.filter((i) => i.match_type === "UNMATCHED").length;
    const total = m + p + u;
    const rate = total > 0 ? ((m / total) * 100).toFixed(1) : "0.0";
    return { m, p, u, total, rate };
  }, [allItems]);

  const [today, setToday] = useState("");
  useEffect(() => { setToday(new Date().toLocaleDateString("vi-VN", { day: "2-digit", month: "2-digit", year: "numeric" })); }, []);

  return (
    <>
      {/* page header */}
      <div className="ph">
        <div>
          <div className="ph-title">Tổng quan đối soát · {today}</div>
          <div className="ph-sub">Phiên auto-recon · 06:00 ICT · 1,124 dòng từ VCB · CTB · Binance · Hoàn tất 06:04 (4m 12s)</div>
        </div>
        <div className="ph-act">
          <span className="tiny" style={{ marginRight: 6 }}>CHU KỲ</span>
          <div className="seg">
            <div className="seg-i">Hôm nay</div>
            <div className="seg-i on">Tuần này</div>
            <div className="seg-i">Tháng</div>
            <div className="seg-i">Quý</div>
          </div>
          <button className="bt"><span style={{ fontSize: 13, lineHeight: 1 }}>⎙</span> Xuất PDF</button>
          <button className="bt dark"><span style={{ fontSize: 13, lineHeight: 1 }}>⟳</span> Chạy lại đối soát</button>
        </div>
      </div>

      {/* body */}
      <div style={{ flex: 1, overflow: "auto" }}>
        <div className="p4 c gap-3">

          {/* KPI row */}
          <div className="kpi-grid" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(155px,1fr))" }}>
            <Kpi tone="green" label="Match rate" value={`${counts.rate}%`}
              sub={<><span className="kpi-up">▲ 1.2pp</span> vs tuần trước</>} />
            <Kpi label="Đã khớp" value={String(counts.m)}
              sub={<><span className="kpi-up">▲ 23</span> hôm nay</>} />
            <Kpi tone="amber" label="Partial" value={String(counts.p)} sub="±0.5% tolerance" />
            <Kpi tone="red" label="Unmatched" value={String(counts.u)}
              sub={<><span className="kpi-dn">▲ 4</span> từ VCB batch</>} />
            <Kpi label="GMV đã đối soát" value="₫2.14T"
              sub={<><span className="kpi-up">▲ 11.7%</span> · {counts.total} txn</>} />
          </div>

          {/* main split */}
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(320px,1fr))", gap: 12 }}>
            {/* bar chart */}
            <div className="pn">
              <div className="pn-h">
                <div className="pn-t">Sản lượng đối soát · 7 ngày</div>
                <span className="pn-tag info">VCB · CTB · BNB</span>
                <div className="pn-act">
                  <button className="bt xs ghost">Bar</button>
                  <button className="bt xs">Stacked</button>
                </div>
              </div>
              <div className="pn-b" style={{ padding: "14px 18px" }}>
                <BarChart7d />
                <div style={{ display: "flex", gap: 18, marginTop: 14, fontSize: 10, color: "var(--t2)" }}>
                  <LegItem c="var(--green)" l="Matched" />
                  <LegItem c="var(--amber)" l="Partial" />
                  <LegItem c="var(--red)" l="Unmatched" />
                  <span style={{ marginLeft: "auto", fontSize: 9.5, letterSpacing: ".05em" }}>
                    Trung bình match rate <b style={{ color: "var(--t0)" }}>96.1%</b> · SLA 95%
                  </span>
                </div>
              </div>
            </div>

            {/* sources panel */}
            <div className="pn">
              <div className="pn-h">
                <div className="pn-t">Nguồn dữ liệu · trạng thái import</div>
                <span className="pn-tag live">3/3 LIVE</span>
              </div>
              <div className="c" style={{ padding: "2px 0" }}>
                <SrcRow bank="VCB" name="Vietcombank · BIDV pull" rows="320" run="06:12" matched={308} partial={9} unmatched={3} />
                <SrcRow bank="CTB" name="Citibank intl · SFTP" rows="87" run="18:44" matched={82} partial={3} unmatched={2} />
                <SrcRow bank="BNB" name="Binance · API REST" rows="142" run="23:00" matched={135} partial={0} unmatched={7} warn />
                <SrcRow bank="MOMO" name="MoMo gateway · webhook" rows="575" run="ongoing" matched={322} partial={11} unmatched={0} loading />
              </div>
            </div>
          </div>

          {/* lower split */}
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(280px,1fr))", gap: 12 }}>
            {/* attention queue */}
            <div className="pn">
              <div className="pn-h" style={{ flexWrap: "wrap", rowGap: 6 }}>
                <div className="pn-t">Cần xử lý ngay</div>
                <span className="pn-st" style={{ flex: "1 1 160px", minWidth: 0 }}>
                  {counts.u} unmatched + {counts.p} partial · sắp xếp theo giá trị
                </span>
                <div className="pn-act">
                  <button className="bt xs" style={{ minWidth: 92 }} onClick={() => router.push("/finance/reconciliation")}>Mở worklist →</button>
                </div>
              </div>
              <div style={{ overflowX: "auto" }}>
                <table className="tb-tbl tb-compact">
                  <colgroup>
                    <col style={{ width: "24%" }} />
                    <col style={{ width: 48 }} />
                    <col style={{ width: "25%" }} />
                    <col style={{ width: "32%" }} />
                    <col style={{ width: 86 }} />
                  </colgroup>
                  <thead>
                    <tr>
                      <th>Ref</th>
                      <th>Bank</th>
                      <th className="num">Số tiền</th>
                      <th>Trạng thái</th>
                      <th className="act">Thao tác</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td className="ref">FT24015001</td>
                      <td>VCB</td>
                      <td className="num">₫50.000.000</td>
                      <td><span className="chip u dot">UNMATCHED</span></td>
                      <td className="act"><button className="bt xs">Khớp →</button></td>
                    </tr>
                    <tr>
                      <td className="ref">USD-0049</td>
                      <td>CTB</td>
                      <td className="num">$22.000,00</td>
                      <td><span className="chip u dot">UNMATCHED</span></td>
                      <td className="act"><button className="bt xs">Khớp →</button></td>
                    </tr>
                    <tr>
                      <td className="ref">FT24015002</td>
                      <td>VCB</td>
                      <td className="num">₫12.500.000</td>
                      <td><span className="chip p dot">PARTIAL · -₫62.500</span></td>
                      <td className="act"><button className="bt xs green">Auto</button></td>
                    </tr>
                    <tr>
                      <td className="ref">USD-8821</td>
                      <td>CTB</td>
                      <td className="num">$4.200,00</td>
                      <td><span className="chip p dot">PARTIAL · -$12,60</span></td>
                      <td className="act"><button className="bt xs green">Auto</button></td>
                    </tr>
                    <tr>
                      <td className="ref">FT24015005</td>
                      <td>VCB</td>
                      <td className="num">₫8.900.000</td>
                      <td><span className="chip u dot">UNMATCHED</span></td>
                      <td className="act"><button className="bt xs">Khớp →</button></td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* exception breakdown */}
            <div className="pn">
              <div className="pn-h">
                <div className="pn-t">Lý do không khớp</div>
                <span className="pn-st">7 ngày</span>
              </div>
              <div className="p4 c gap-3">
                {[
                  { l: "Sai số tiền (>0.5%)", v: 11, p: 48, c: "var(--amber)" },
                  { l: "Thiếu txn nội bộ", v: 6, p: 26, c: "var(--red)" },
                  { l: "Sai ngày T+1", v: 3, p: 13, c: "var(--blue)" },
                  { l: "Currency mismatch", v: 2, p: 9, c: "var(--violet)" },
                  { l: "Duplicate stmt", v: 1, p: 4, c: "var(--t2)" },
                ].map((r) => (
                  <div key={r.l}>
                    <div className="r aic jcsb" style={{ marginBottom: 5 }}>
                      <span style={{ fontSize: 10.5, color: "var(--t1)" }}>{r.l}</span>
                      <span className="mnum" style={{ fontSize: 10.5, color: "var(--t0)", fontWeight: 500 }}>
                        {r.v} <span className="t-mute2">· {r.p}%</span>
                      </span>
                    </div>
                    <div className="mb-bar">
                      <div className="mb-fill" style={{ width: r.p + "%", background: r.c }} />
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {/* recent activity */}
            <div className="pn">
              <div className="pn-h">
                <div className="pn-t">Hoạt động gần đây</div>
                <span className="pn-st">Audit feed</span>
              </div>
              <div className="p4">
                <div className="tl">
                  <div className="tl-row">
                    <div className="tl-time">09:38</div>
                    <div className="tl-msg"><b>NT</b> chấp nhận partial <b>FT24015003</b> · -₫43.500</div>
                    <div className="tl-by">→ JV-2401-883 đã đẩy GL</div>
                  </div>
                  <div className="tl-row amb">
                    <div className="tl-time">09:31</div>
                    <div className="tl-msg">Engine: phát hiện <b>2 txn duplicate</b> trong sao kê VCB</div>
                  </div>
                  <div className="tl-row gray">
                    <div className="tl-time">08:55</div>
                    <div className="tl-msg"><b>HM</b> tải lên <b>VCB_15012024.csv</b> · 320 dòng</div>
                  </div>
                  <div className="tl-row">
                    <div className="tl-time">06:04</div>
                    <div className="tl-msg">Phiên auto-recon hoàn tất · {counts.rate}% match rate</div>
                  </div>
                  <div className="tl-row red">
                    <div className="tl-time">06:01</div>
                    <div className="tl-msg">3 cảnh báo high-risk gửi tới CFO</div>
                  </div>
                </div>
              </div>
            </div>
          </div>

        </div>
      </div>
    </>
  );
}

function Kpi({ tone, label, value, sub }: { tone?: string; label: string; value: string; sub: React.ReactNode }) {
  return (
    <div className={"kpi " + (tone || "")}>
      <div className="kpi-bar" />
      <div className="kpi-l">{label}</div>
      <div className="kpi-v">{value}</div>
      <div className="kpi-s">{sub}</div>
    </div>
  );
}

function LegItem({ c, l }: { c: string; l: string }) {
  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
      <i style={{ width: 9, height: 9, background: c, borderRadius: 2 }} />
      {l}
    </span>
  );
}

function BarChart7d() {
  const data = [
    { d: "T2", m: 142, p: 5, u: 1 },
    { d: "T3", m: 158, p: 7, u: 0 },
    { d: "T4", m: 131, p: 4, u: 2 },
    { d: "T5", m: 174, p: 9, u: 3 },
    { d: "T6", m: 189, p: 6, u: 1 },
    { d: "T7", m: 88, p: 3, u: 0 },
    { d: "CN", m: 124, p: 4, u: 1 },
  ];
  const W = 720, H = 200, pad = { l: 30, r: 10, t: 14, b: 24 };
  const max = 220;
  const bw = ((W - pad.l - pad.r) / data.length) * 0.6;
  const gap = (W - pad.l - pad.r) / data.length;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", height: 200 }}>
      {[0, 50, 100, 150, 200].map((y) => (
        <g key={y}>
          <line
            x1={pad.l} y1={pad.t + (1 - y / max) * (H - pad.t - pad.b)}
            x2={W - pad.r} y2={pad.t + (1 - y / max) * (H - pad.t - pad.b)}
            stroke="#dde3ea" strokeDasharray="2 3"
          />
          <text
            x={pad.l - 6} y={pad.t + (1 - y / max) * (H - pad.t - pad.b) + 3}
            fontSize="9" fill="#9aa094" textAnchor="end" fontFamily="JetBrains Mono"
          >
            {y}
          </text>
        </g>
      ))}
      {data.map((d, i) => {
        const x = pad.l + i * gap + (gap - bw) / 2;
        const yBase = H - pad.b;
        const sc = (H - pad.t - pad.b) / max;
        const hM = d.m * sc, hP = d.p * sc, hU = d.u * sc;
        const total = d.m + d.p + d.u;
        return (
          <g key={i}>
            <rect x={x} y={yBase - hM - hP - hU} width={bw} height={hU} fill="#c03030" />
            <rect x={x} y={yBase - hM - hP} width={bw} height={hP} fill="#8a5200" />
            <rect x={x} y={yBase - hM} width={bw} height={hM} fill="#1a7a50" />
            <text x={x + bw / 2} y={H - 8} fontSize="9.5" fill="#6a736e" textAnchor="middle" fontFamily="JetBrains Mono">{d.d}</text>
            <text x={x + bw / 2} y={yBase - hM - hP - hU - 4} fontSize="9" fill="#3a4540" textAnchor="middle" fontFamily="JetBrains Mono" fontWeight="500">{total}</text>
          </g>
        );
      })}
    </svg>
  );
}

function SrcRow({ bank, name, rows, run, matched, partial, unmatched, warn, loading }: {
  bank: string; name: string; rows: string; run: string;
  matched: number; partial: number; unmatched: number;
  warn?: boolean; loading?: boolean;
}) {
  return (
    <div className="r aic gap-3" style={{ padding: "10px 14px", borderBottom: "1px solid var(--border)" }}>
      <div style={{ width: 38, height: 38, borderRadius: 4, background: "var(--bg2)", border: "1px solid var(--border)", display: "flex", alignItems: "center", justifyContent: "center", fontSize: 10, fontWeight: 600, color: "var(--t1)", letterSpacing: ".04em" }}>
        {bank}
      </div>
      <div className="f1" style={{ minWidth: 0 }}>
        <div style={{ fontSize: 11, fontWeight: 500, color: "var(--t0)" }}>{name}</div>
        <div style={{ fontSize: 9.5, color: "var(--t3)", marginTop: 2 }}>{rows} dòng · phiên {run}</div>
      </div>
      <div style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 10 }}>
        <span style={{ color: "var(--green-d)" }}>✓ {matched}</span>
        <span style={{ color: "var(--amber-d)" }}>≈ {partial}</span>
        <span style={{ color: "var(--red-d)" }}>✗ {unmatched}</span>
      </div>
      <span className={"chip dot " + (loading ? "s" : warn ? "p" : "m")} style={{ minWidth: 62, justifyContent: "center" }}>
        {loading ? "RUNNING" : warn ? "CHECK" : "OK"}
      </span>
    </div>
  );
}
