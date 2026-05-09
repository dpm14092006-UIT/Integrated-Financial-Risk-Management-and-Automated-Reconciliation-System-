"use client";

import { useState } from "react";

const RUNS = [
  { id: "2401-15-1", time: "15/01 06:04", trig: "auto · cron", rows: "1,124", m: "1,094", rate: "97.3%", dur: "4m 12s", status: "ok", sel: true },
  { id: "2401-15-0", time: "15/01 09:38", trig: "manual · NT", rows: "3", m: "2", rate: "66%", dur: "2s", status: "ok", sub: "re-run cho 3 partial" },
  { id: "2401-14-1", time: "14/01 06:08", trig: "auto · cron", rows: "1,089", m: "1,058", rate: "97.1%", dur: "3m 58s", status: "ok" },
  { id: "2401-13-2", time: "13/01 18:22", trig: "manual · HM", rows: "142", m: "135", rate: "95.0%", dur: "42s", status: "ok", sub: "binance batch" },
  { id: "2401-13-1", time: "13/01 06:12", trig: "auto · cron", rows: "978", m: "942", rate: "96.3%", dur: "4m 02s", status: "ok" },
  { id: "2401-12-1", time: "12/01 06:09", trig: "auto · cron", rows: "1,201", m: "1,140", rate: "94.9%", dur: "5m 18s", status: "warn", sub: "3 lỗi parse · skipped" },
  { id: "2401-11-1", time: "11/01 06:11", trig: "auto · cron", rows: "892", m: "881", rate: "98.7%", dur: "3m 41s", status: "ok" },
  { id: "2401-10-2", time: "10/01 23:01", trig: "failover", rows: "—", m: "—", rate: "—", dur: "—", status: "fail", sub: "DuckDB OOM · retried" },
  { id: "2401-10-1", time: "10/01 06:08", trig: "auto · cron", rows: "1,047", m: "1,012", rate: "96.7%", dur: "4m 22s", status: "ok" },
];

const RULE_HITS = [
  { r: "R-01 · Exact match", h: 624, p: 74 },
  { r: "R-02 · Phí MDR 0.5%", h: 142, p: 17 },
  { r: "R-03 · SWIFT fee USD", h: 38, p: 5 },
  { r: "R-04 · T+1 settlement", h: 29, p: 3 },
  { r: "R-10 · ML tolerance XGB", h: 14, p: 1 },
];

const LOGS = [
  { t: "06:00:00", lv: "INFO", m: "cron triggered · run_id=2401-15-1" },
  { t: "06:00:01", lv: "INFO", m: "loading sources · VCB CTB BNB MOMO" },
  { t: "06:00:14", lv: "INFO", m: "VCB SFTP pull · 320 rows · checksum OK" },
  { t: "06:00:38", lv: "INFO", m: "CTB SFTP pull · 87 rows" },
  { t: "06:01:02", lv: "INFO", m: "BNB API pull · 142 rows" },
  { t: "06:01:24", lv: "INFO", m: "rules engine starting · 12 active rules" },
  { t: "06:02:18", lv: "WARN", m: "2 duplicate stmt entries skipped · VCB" },
  { t: "06:03:45", lv: "INFO", m: "ML tolerance pass · 14 fuzzy matches" },
  { t: "06:04:08", lv: "INFO", m: "GL post · 847 journal vouchers" },
  { t: "06:04:12", lv: "INFO", m: "run completed · match_rate=0.973", ok: true },
];

export default function RunHistoryPage() {
  const [selectedRun, setSelectedRun] = useState(RUNS[0]);
  const [period, setPeriod] = useState("7d");

  return (
    <>
      {/* page header */}
      <div className="ph">
        <div>
          <div className="ph-title">Phiên chạy đối soát</div>
          <div className="ph-sub">90 phiên · auto 06:00 hằng ngày + manual triggers · giữ lại 365 ngày</div>
        </div>
        <div className="ph-act">
          <div className="seg">
            {["7d", "30d", "90d"].map((p) => (
              <div key={p} className={"seg-i" + (period === p ? " on" : "")} onClick={() => setPeriod(p)}>{p}</div>
            ))}
          </div>
          <button className="bt"><span style={{ fontSize: 13 }}>↻</span> Re-run</button>
          <button className="bt dark">▶ Chạy ngay</button>
        </div>
      </div>

      <div style={{ flex: 1, overflow: "auto", padding: 16, display: "grid", gridTemplateColumns: "1.1fr 1.4fr", gap: 14 }}>

        {/* LEFT — runs list */}
        <div className="pn">
          <div className="pn-h">
            <div className="pn-t">7 ngày · 12 phiên</div>
            <span className="pn-tag live">2 đang chạy</span>
          </div>
          <table className="tb-tbl">
            <thead>
              <tr>
                <th>Phiên</th>
                <th>Trigger</th>
                <th className="num">Dòng</th>
                <th className="num">Match</th>
                <th className="num">Rate</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {RUNS.map((run) => (
                <tr
                  key={run.id}
                  className={selectedRun.id === run.id ? "sel" : ""}
                  style={{ cursor: "pointer" }}
                  onClick={() => setSelectedRun(run)}
                >
                  <td>
                    <div className="ref">{run.id}</div>
                    <div className="muted" style={{ fontSize: 9.5 }}>{run.time}</div>
                  </td>
                  <td className="muted">
                    {run.trig}
                    {run.sub && <div style={{ fontSize: 9.5, color: "var(--t3)" }}>{run.sub}</div>}
                  </td>
                  <td className="num mnum">{run.rows}</td>
                  <td className="num mnum" style={{ color: "var(--t0)", fontWeight: 500 }}>{run.m}</td>
                  <td className="num mnum">{run.rate}</td>
                  <td>
                    <span className={"chip " + (run.status === "ok" ? "m" : run.status === "warn" ? "p" : "u")}
                      style={{ minWidth: 48, justifyContent: "center" }}>
                      {run.status === "ok" ? "✓" : run.status === "warn" ? "!" : "✗"}
                      {" " + (run.dur === "—" ? "FAIL" : run.dur)}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {/* RIGHT — run detail */}
        <div className="c gap-3" style={{ minWidth: 0 }}>
          <div className="pn">
            <div className="pn-h" style={{ background: "var(--bg2)" }}>
              <div className="pn-t">RUN #{selectedRun.id} · {selectedRun.trig}</div>
              <span className={"pn-tag " + (selectedRun.status === "ok" ? "live" : selectedRun.status === "warn" ? "warn" : "")}>
                {selectedRun.status === "ok" ? "SUCCESS" : selectedRun.status === "warn" ? "WARNING" : "FAILED"}
              </span>
              <span className="pn-st">{selectedRun.time} · {selectedRun.dur}</span>
              <div className="pn-act">
                <button className="bt xs ghost">↻ Re-run</button>
                <button className="bt xs ghost">⎙ Báo cáo</button>
              </div>
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(4,1fr)", gap: 1, background: "var(--border)" }}>
              <RunStat l="Dòng xử lý" v={selectedRun.rows} />
              <RunStat l="Match rate" v={selectedRun.rate} tone="green" />
              <RunStat l="Auto post" v={selectedRun.m + " JV"} />
              <RunStat l="Thời gian" v={selectedRun.dur} />
            </div>
          </div>

          {/* breakdown by source */}
          <div className="pn">
            <div className="pn-h"><div className="pn-t">Theo nguồn</div></div>
            <table className="tb-tbl">
              <thead>
                <tr>
                  <th>Nguồn</th>
                  <th className="num">In</th>
                  <th className="num">Match</th>
                  <th className="num">Partial</th>
                  <th className="num">Unmatch</th>
                  <th>Bar</th>
                </tr>
              </thead>
              <tbody>
                {[
                  { src: "VCB", inn: 320, m: 308, p: 9, u: 3 },
                  { src: "CTB", inn: 87, m: 82, p: 3, u: 2 },
                  { src: "BNB", inn: 142, m: 135, p: 0, u: 7 },
                  { src: "MOMO", inn: 575, m: 569, p: 6, u: 0 },
                ].map((s) => (
                  <tr key={s.src}>
                    <td className="ref">{s.src}</td>
                    <td className="num mnum">{s.inn}</td>
                    <td className="num mnum" style={{ color: "var(--green-d)", fontWeight: 500 }}>{s.m}</td>
                    <td className="num mnum" style={{ color: "var(--amber-d)" }}>{s.p}</td>
                    <td className="num mnum" style={{ color: "var(--red-d)" }}>{s.u}</td>
                    <td style={{ width: 140 }}>
                      <div style={{ display: "flex", height: 8, borderRadius: 2, overflow: "hidden", background: "var(--bg3)" }}>
                        <span style={{ width: (s.m / s.inn * 100) + "%", background: "var(--green)" }} />
                        <span style={{ width: (s.p / s.inn * 100) + "%", background: "var(--amber)" }} />
                        <span style={{ width: (s.u / s.inn * 100) + "%", background: "var(--red)" }} />
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* by rule */}
          <div className="pn">
            <div className="pn-h"><div className="pn-t">Theo quy tắc</div></div>
            <div className="p4 c gap-3">
              {RULE_HITS.map((r) => (
                <div key={r.r}>
                  <div className="r aic jcsb" style={{ marginBottom: 4 }}>
                    <span style={{ fontSize: 10.5, color: "var(--t1)" }}>{r.r}</span>
                    <span className="mnum" style={{ fontSize: 10.5, color: "var(--t0)", fontWeight: 500 }}>{r.h} hits · {r.p}%</span>
                  </div>
                  <div className="mb-bar"><div className="mb-fill" style={{ width: r.p + "%" }} /></div>
                </div>
              ))}
            </div>
          </div>

          {/* logs */}
          <div className="pn" style={{ flex: 1 }}>
            <div className="pn-h">
              <div className="pn-t">System log</div>
              <span className="pn-st">{LOGS.length} dòng · cấp INFO+</span>
            </div>
            <div style={{ background: "#0b1220", color: "#e8f0f8", padding: 12, fontFamily: "var(--mono)", fontSize: 10.5, lineHeight: 1.7, fontVariantNumeric: "tabular-nums", overflow: "auto", flex: 1 }}>
              {LOGS.map((log, i) => (
                <div key={i} style={{ display: "grid", gridTemplateColumns: "72px 56px 1fr", gap: 8, padding: "1px 0" }}>
                  <span style={{ color: "#4a6880" }}>{log.t}</span>
                  <span style={{ color: log.lv === "WARN" ? "#f5a623" : log.lv === "ERROR" ? "#ff4a4a" : log.ok ? "#39d98a" : "#1e90ff", fontWeight: 500 }}>{log.lv}</span>
                  <span>{log.m}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </>
  );
}

function RunStat({ l, v, tone }: { l: string; v: string; tone?: string }) {
  return (
    <div style={{ background: "var(--bg1)", padding: "14px 16px" }}>
      <div className="tiny">{l}</div>
      <div className="mnum" style={{ fontFamily: "var(--display)", fontSize: 22, fontWeight: 600, color: tone === "green" ? "var(--green-d)" : "var(--t0)", marginTop: 5, lineHeight: 1 }}>{v}</div>
    </div>
  );
}
