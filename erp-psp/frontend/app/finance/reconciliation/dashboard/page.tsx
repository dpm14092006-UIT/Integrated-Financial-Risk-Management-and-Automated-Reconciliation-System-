"use client";

import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { useRouter } from "next/navigation";
import { reconciliationService } from "../../../../lib/services";
import { useLanguage } from "../../../../lib/i18n";

export default function ReconDashboardPage() {
  const router = useRouter();
  const { locale, formatDate } = useLanguage();
  const { data: allItems = [] } = useQuery({
    queryKey: ["reconciliation", "ALL"],
    queryFn: () => reconciliationService.listResults({}),
  });

  const counts = useMemo(() => {
    const matched = allItems.filter((item) => item.match_type === "MATCHED").length;
    const partial = allItems.filter((item) => item.match_type === "PARTIAL").length;
    const unmatched = allItems.filter((item) => item.match_type === "UNMATCHED").length;
    const total = matched + partial + unmatched;
    const rate = total > 0 ? ((matched / total) * 100).toFixed(1) : "0.0";
    return { matched, partial, unmatched, total, rate };
  }, [allItems]);

  const copy = locale === "vi" ? VI : EN;
  const today = formatDate(new Date(), { day: "2-digit", month: "2-digit", year: "numeric" });

  return (
    <>
      <div className="ph">
        <div>
          <div className="ph-title">{copy.title} · {today}</div>
          <div className="ph-sub">{copy.subtitle}</div>
        </div>
        <div className="ph-act">
          <span className="tiny" style={{ marginRight: 6 }}>{copy.period}</span>
          <div className="seg">
            <div className="seg-i">{copy.today}</div>
            <div className="seg-i on">{copy.week}</div>
            <div className="seg-i">{copy.month}</div>
            <div className="seg-i">{copy.quarter}</div>
          </div>
          <button className="bt"><span style={{ fontSize: 13, lineHeight: 1 }}>⎙</span> {copy.exportPdf}</button>
          <button className="bt dark"><span style={{ fontSize: 13, lineHeight: 1 }}>⟳</span> {copy.rerun}</button>
        </div>
      </div>

      <div style={{ flex: 1, overflow: "auto" }}>
        <div className="p4 c gap-3">
          <div className="kpi-grid" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(155px,1fr))" }}>
            <Kpi tone="green" label="Match rate" value={`${counts.rate}%`} sub={<><span className="kpi-up">▲ 1.2pp</span> {copy.vsLastWeek}</>} />
            <Kpi label={copy.matched} value={String(counts.matched)} sub={<><span className="kpi-up">▲ 23</span> {copy.todayLower}</>} />
            <Kpi tone="amber" label={copy.partial} value={String(counts.partial)} sub="±0.5% tolerance" />
            <Kpi tone="red" label={copy.unmatched} value={String(counts.unmatched)} sub={<><span className="kpi-dn">▲ 4</span> {copy.fromVcb}</>} />
            <Kpi label={copy.gmv} value="₫2.14T" sub={<><span className="kpi-up">▲ 11.7%</span> · {counts.total} txn</>} />
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(320px,1fr))", gap: 12 }}>
            <Panel title={copy.volume7d} tag="VCB · CTB · BNB">
              <BarChart7d locale={locale} />
              <div style={{ display: "flex", gap: 18, marginTop: 14, fontSize: 10, color: "var(--t2)", flexWrap: "wrap" }}>
                <Legend color="var(--green)" label={copy.matched} />
                <Legend color="var(--amber)" label={copy.partial} />
                <Legend color="var(--red)" label={copy.unmatched} />
                <span style={{ marginLeft: "auto", fontSize: 9.5, letterSpacing: ".05em" }}>
                  {copy.avgRate} <b style={{ color: "var(--t0)" }}>96.1%</b> · SLA 95%
                </span>
              </div>
            </Panel>

            <Panel title={copy.sources} tag="3/3 LIVE">
              <SourceRow bank="VCB" name="Vietcombank · BIDV pull" rows="320" run="06:12" matched={308} partial={9} unmatched={3} locale={locale} />
              <SourceRow bank="CTB" name="Citibank intl · SFTP" rows="87" run="18:44" matched={82} partial={3} unmatched={2} locale={locale} />
              <SourceRow bank="BNB" name="Binance · API REST" rows="142" run="23:00" matched={135} partial={0} unmatched={7} warn locale={locale} />
              <SourceRow bank="MOMO" name="MoMo gateway · webhook" rows="575" run="ongoing" matched={322} partial={11} unmatched={0} loading locale={locale} />
            </Panel>
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(280px,1fr))", gap: 12 }}>
            <Panel title={copy.attention} subtitle={`${counts.unmatched} unmatched + ${counts.partial} partial · ${copy.sortByValue}`}>
              <div style={{ overflowX: "auto" }}>
                <table className="tb-tbl tb-compact">
                  <thead>
                    <tr>
                      <th>Ref</th>
                      <th>Bank</th>
                      <th className="num">{copy.amount}</th>
                      <th>{copy.status}</th>
                      <th className="act">{copy.action}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {ATTENTION_ROWS.map((row) => (
                      <tr key={row.ref}>
                        <td className="ref">{row.ref}</td>
                        <td>{row.bank}</td>
                        <td className="num">{row.amount}</td>
                        <td><span className={`chip ${row.type === "PARTIAL" ? "p" : "u"} dot`}>{row.status}</span></td>
                        <td className="act"><button className="bt xs" onClick={() => router.push("/finance/reconciliation")}>{copy.match}</button></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>

            <Panel title={copy.reasons} subtitle="7 days">
              <div className="p4 c gap-3">
                {copy.reasonRows.map((row) => (
                  <div key={row.label}>
                    <div className="r aic jcsb" style={{ marginBottom: 5 }}>
                      <span style={{ fontSize: 10.5, color: "var(--t1)" }}>{row.label}</span>
                      <span className="mnum" style={{ fontSize: 10.5, color: "var(--t0)", fontWeight: 500 }}>{row.value} <span className="t-mute2">· {row.percent}%</span></span>
                    </div>
                    <div className="mb-bar"><div className="mb-fill" style={{ width: `${row.percent}%`, background: row.color }} /></div>
                  </div>
                ))}
              </div>
            </Panel>

            <Panel title={copy.recent} subtitle="Audit feed">
              <div className="p4">
                <div className="tl">
                  {copy.auditRows.map((row) => (
                    <div key={row.time + row.text} className={`tl-row ${row.tone ?? ""}`}>
                      <div className="tl-time">{row.time}</div>
                      <div className="tl-msg">{row.text}</div>
                      {row.note && <div className="tl-by">{row.note}</div>}
                    </div>
                  ))}
                </div>
              </div>
            </Panel>
          </div>
        </div>
      </div>
    </>
  );
}

function Kpi({ tone, label, value, sub }: { tone?: string; label: string; value: string; sub: React.ReactNode }) {
  return (
    <div className={`kpi ${tone || ""}`}>
      <div className="kpi-bar" />
      <div className="kpi-l">{label}</div>
      <div className="kpi-v">{value}</div>
      <div className="kpi-s">{sub}</div>
    </div>
  );
}

function Panel({ title, subtitle, tag, children }: { title: string; subtitle?: string; tag?: string; children: React.ReactNode }) {
  return (
    <div className="pn">
      <div className="pn-h" style={{ flexWrap: "wrap", rowGap: 6 }}>
        <div className="pn-t">{title}</div>
        {subtitle && <span className="pn-st" style={{ flex: "1 1 160px", minWidth: 0 }}>{subtitle}</span>}
        {tag && <span className="pn-tag info">{tag}</span>}
      </div>
      <div className="pn-b" style={{ padding: "14px 18px" }}>{children}</div>
    </div>
  );
}

function Legend({ color, label }: { color: string; label: string }) {
  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
      <i style={{ width: 9, height: 9, background: color, borderRadius: 2 }} />
      {label}
    </span>
  );
}

function BarChart7d({ locale }: { locale: "vi" | "en" }) {
  const days = locale === "vi" ? ["T2", "T3", "T4", "T5", "T6", "T7", "CN"] : ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  const data = [142, 158, 131, 174, 189, 88, 124];
  const max = 220;
  return (
    <svg viewBox="0 0 720 200" style={{ width: "100%", height: 200 }}>
      {[0, 50, 100, 150, 200].map((y) => (
        <g key={y}>
          <line x1={30} y1={14 + (1 - y / max) * 162} x2={710} y2={14 + (1 - y / max) * 162} stroke="#dde3ea" strokeDasharray="2 3" />
          <text x={24} y={17 + (1 - y / max) * 162} fontSize="9" fill="#9aa094" textAnchor="end" fontFamily="JetBrains Mono">{y}</text>
        </g>
      ))}
      {data.map((value, index) => {
        const gap = 680 / data.length;
        const width = gap * 0.6;
        const x = 30 + index * gap + (gap - width) / 2;
        const height = value * (162 / max);
        return (
          <g key={days[index]}>
            <rect x={x} y={176 - height} width={width} height={height} fill="#1a7a50" />
            <text x={x + width / 2} y={192} fontSize="9.5" fill="#6a736e" textAnchor="middle" fontFamily="JetBrains Mono">{days[index]}</text>
            <text x={x + width / 2} y={172 - height} fontSize="9" fill="#3a4540" textAnchor="middle" fontFamily="JetBrains Mono" fontWeight="500">{value}</text>
          </g>
        );
      })}
    </svg>
  );
}

function SourceRow({ bank, name, rows, run, matched, partial, unmatched, warn, loading, locale }: {
  bank: string; name: string; rows: string; run: string; matched: number; partial: number; unmatched: number; warn?: boolean; loading?: boolean; locale: "vi" | "en";
}) {
  return (
    <div className="r aic gap-3" style={{ padding: "10px 0", borderBottom: "1px solid var(--border)" }}>
      <div style={{ width: 38, height: 38, borderRadius: 4, background: "var(--bg2)", border: "1px solid var(--border)", display: "flex", alignItems: "center", justifyContent: "center", fontSize: 10, fontWeight: 600, color: "var(--t1)", letterSpacing: ".04em" }}>{bank}</div>
      <div className="f1" style={{ minWidth: 0 }}>
        <div style={{ fontSize: 11, fontWeight: 500, color: "var(--t0)" }}>{name}</div>
        <div style={{ fontSize: 9.5, color: "var(--t3)", marginTop: 2 }}>{rows} {locale === "vi" ? "dòng · phiên" : "rows · run"} {run}</div>
      </div>
      <div style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 10 }}>
        <span style={{ color: "var(--green-d)" }}>✓ {matched}</span>
        <span style={{ color: "var(--amber-d)" }}>≈ {partial}</span>
        <span style={{ color: "var(--red-d)" }}>✕ {unmatched}</span>
      </div>
      <span className={`chip dot ${loading ? "s" : warn ? "p" : "m"}`} style={{ minWidth: 62, justifyContent: "center" }}>
        {loading ? "RUNNING" : warn ? "CHECK" : "OK"}
      </span>
    </div>
  );
}

const ATTENTION_ROWS = [
  { ref: "FT24015001", bank: "VCB", amount: "₫50.000.000", type: "UNMATCHED", status: "UNMATCHED" },
  { ref: "USD-0049", bank: "CTB", amount: "$22,000.00", type: "UNMATCHED", status: "UNMATCHED" },
  { ref: "FT24015002", bank: "VCB", amount: "₫12.500.000", type: "PARTIAL", status: "PARTIAL · -₫62.500" },
  { ref: "USD-8821", bank: "CTB", amount: "$4,200.00", type: "PARTIAL", status: "PARTIAL · -$12.60" },
];

const VI = {
  title: "Tổng quan đối soát",
  subtitle: "Phiên auto-recon · 06:00 ICT · 1,124 dòng từ VCB · CTB · Binance · Hoàn tất 06:04 (4m 12s)",
  period: "CHU KỲ",
  today: "Hôm nay",
  week: "Tuần này",
  month: "Tháng",
  quarter: "Quý",
  exportPdf: "Xuất PDF",
  rerun: "Chạy lại đối soát",
  matched: "Đã khớp",
  partial: "Khớp một phần",
  unmatched: "Chưa khớp",
  vsLastWeek: "so với tuần trước",
  todayLower: "hôm nay",
  fromVcb: "từ VCB batch",
  gmv: "GMV đã đối soát",
  volume7d: "Sản lượng đối soát · 7 ngày",
  avgRate: "Trung bình match rate",
  sources: "Nguồn dữ liệu · trạng thái import",
  attention: "Cần xử lý ngay",
  sortByValue: "sắp xếp theo giá trị",
  amount: "Số tiền",
  status: "Trạng thái",
  action: "Thao tác",
  match: "Khớp →",
  reasons: "Lý do không khớp",
  recent: "Hoạt động gần đây",
  reasonRows: [
    { label: "Sai số tiền (>0.5%)", value: 11, percent: 48, color: "var(--amber)" },
    { label: "Thiếu txn nội bộ", value: 6, percent: 26, color: "var(--red)" },
    { label: "Sai ngày T+1", value: 3, percent: 13, color: "var(--blue)" },
    { label: "Currency mismatch", value: 2, percent: 9, color: "var(--violet)" },
    { label: "Duplicate stmt", value: 1, percent: 4, color: "var(--t2)" },
  ],
  auditRows: [
    { time: "09:38", text: "NT chấp nhận partial FT24015003 · -₫43.500", note: "→ JV-2401-883 đã đẩy GL" },
    { time: "09:31", text: "Engine phát hiện 2 txn duplicate trong sao kê VCB", tone: "amb" },
    { time: "08:55", text: "HM tải lên VCB_15012024.csv · 320 dòng", tone: "gray" },
    { time: "06:04", text: "Phiên auto-recon hoàn tất · match rate cập nhật" },
  ],
};

const EN = {
  title: "Reconciliation Overview",
  subtitle: "Auto-recon run · 06:00 ICT · 1,124 rows from VCB · CTB · Binance · Completed 06:04 (4m 12s)",
  period: "PERIOD",
  today: "Today",
  week: "This week",
  month: "Month",
  quarter: "Quarter",
  exportPdf: "Export PDF",
  rerun: "Rerun reconciliation",
  matched: "Matched",
  partial: "Partial",
  unmatched: "Unmatched",
  vsLastWeek: "vs last week",
  todayLower: "today",
  fromVcb: "from VCB batch",
  gmv: "Reconciled GMV",
  volume7d: "Reconciliation volume · 7 days",
  avgRate: "Average match rate",
  sources: "Data sources · import status",
  attention: "Needs attention",
  sortByValue: "sorted by value",
  amount: "Amount",
  status: "Status",
  action: "Action",
  match: "Match →",
  reasons: "Mismatch reasons",
  recent: "Recent activity",
  reasonRows: [
    { label: "Amount mismatch (>0.5%)", value: 11, percent: 48, color: "var(--amber)" },
    { label: "Missing internal txn", value: 6, percent: 26, color: "var(--red)" },
    { label: "Wrong T+1 date", value: 3, percent: 13, color: "var(--blue)" },
    { label: "Currency mismatch", value: 2, percent: 9, color: "var(--violet)" },
    { label: "Duplicate stmt", value: 1, percent: 4, color: "var(--t2)" },
  ],
  auditRows: [
    { time: "09:38", text: "NT accepted partial FT24015003 · -₫43,500", note: "→ JV-2401-883 posted to GL" },
    { time: "09:31", text: "Engine detected 2 duplicate txns in VCB statement", tone: "amb" },
    { time: "08:55", text: "HM uploaded VCB_15012024.csv · 320 rows", tone: "gray" },
    { time: "06:04", text: "Auto-recon run completed · match rate refreshed" },
  ],
};
