"use client";

import { useCallback, useState } from "react";
import { useImportStatement } from "../../../../hooks/useReconciliation";

type Step = 1 | 2 | 3 | 4;

const COLUMN_MAP = [
  { csv: "Ngày GD", sample: "15/01/2024", target: "transaction_date", type: "DATE", ok: true },
  { csv: "Mã GD", sample: "FT24015001", target: "txn_ref", type: "STRING", ok: true },
  { csv: "Số tiền", sample: "50.000.000", target: "amount", type: "DECIMAL", ok: true },
  { csv: "Nội dung", sample: "MERCHANT PAYOUT ABC CO", target: "description", type: "STRING", ok: true },
  { csv: "Số dư sau", sample: "1.234.567.890", target: "running_balance", type: "DECIMAL", ok: true },
  { csv: "Loại GD", sample: "CREDIT", target: "direction", type: "ENUM", ok: true },
  { csv: "Chi nhánh", sample: "HCM-001", target: "branch_code", type: "STRING", warn: true },
  { csv: "Đối tác", sample: "CTY TNHH ABC", target: "counterparty", type: "STRING", ok: true },
  { csv: "Currency", sample: "VND", target: "currency", type: "ENUM", ok: true },
];

const PREVIEW_ROWS = [
  { ref: "FT24015001", date: "15/01/2024", amt: "₫50.000.000", desc: "MERCHANT PAYOUT ABC CO", dir: "CREDIT", ok: true },
  { ref: "FT24015002", date: "15/01/2024", amt: "₫12.500.000", desc: "RECONCILE FEE VCB", dir: "DEBIT", ok: true },
  { ref: "FT24015003", date: "15/01/2024", amt: "₫8.900.000", desc: "PHI DICH VU THANG 1", dir: "DEBIT", ok: true },
  { ref: "FT24014099", date: "14/01/2024", amt: "₫6.500.000", desc: "TRA PHI DOI TAC 12.2024", dir: "DEBIT", ok: true, dup: true },
  { ref: "FT24014098", date: "14/01/2024", amt: "₫6.500.000", desc: "TRA PHI DOI TAC 12.2024", dir: "DEBIT", warn: true, dup: true },
];

export default function ImportPage() {
  const [step, setStep] = useState<Step>(1);
  const [bank, setBank] = useState<"VCB" | "CTB" | "BINANCE">("VCB");
  const [fileName, setFileName] = useState<string | null>(null);
  const [progress, setProgress] = useState(0);
  const importMut = useImportStatement();

  const onFile = useCallback((file: File | undefined) => {
    if (!file) return;
    setFileName(file.name);
    setProgress(0);
    setStep(2);
  }, []);

  const doImport = useCallback(() => {
    setStep(4);
    setProgress(0);
    const timer = setInterval(() => {
      setProgress((p) => {
        if (p >= 100) { clearInterval(timer); return 100; }
        return p + 10;
      });
    }, 200);
  }, []);

  return (
    <>
      {/* page header */}
      <div className="ph">
        <div>
          <div className="ph-title">Import sao kê ngân hàng</div>
          <div className="ph-sub">CSV · XLSX · OFX · Auto-detect encoding (UTF-8 / Windows-1252) · Map cột thông minh</div>
        </div>
        <div className="ph-act">
          <button className="bt ghost">Lịch sử import</button>
          <button className="bt blue">+ Cấu hình ngân hàng mới</button>
        </div>
      </div>

      <div style={{ flex: 1, overflow: "auto", padding: 18, display: "grid", gridTemplateColumns: "1.6fr 1fr", gap: 14 }}>

        {/* LEFT — wizard */}
        <div className="c gap-3" style={{ minWidth: 0 }}>
          {/* stepper */}
          <div className="pn">
            <div className="r" style={{ padding: "14px 18px" }}>
              <StepItem n={1} t="Tải lên" s={fileName ? `${fileName} · đã tải lên` : "Chọn file CSV/XLSX"} done={step > 1} cur={step === 1} />
              <StepItem n={2} t="Map cột" s="9/9 cột nhận diện · 1 cảnh báo" done={step > 2} cur={step === 2} />
              <StepItem n={3} t="Xem trước" s="320 dòng · 0 lỗi · 8 trùng" done={step > 3} cur={step === 3} />
              <StepItem n={4} t="Nhập & chạy đối soát" s="" cur={step === 4} last />
            </div>
          </div>

          {/* step 1 — upload */}
          {step === 1 && (
            <div className="pn">
              <div className="pn-h"><div className="pn-t">Bước 1 · Tải lên file sao kê</div></div>
              <div style={{ padding: 24 }}>
                <div style={{ display: "flex", gap: 8, marginBottom: 16 }}>
                  {(["VCB", "CTB", "BINANCE"] as const).map((b) => (
                    <button
                      key={b}
                      className={"bt sm" + (bank === b ? " dark" : " ghost")}
                      onClick={() => setBank(b)}
                    >
                      {b}
                    </button>
                  ))}
                </div>
                <label style={{
                  display: "block",
                  border: "2px dashed var(--border2)",
                  borderRadius: 4,
                  padding: "40px 24px",
                  textAlign: "center",
                  cursor: "pointer",
                  transition: "all .15s",
                }}>
                  <div style={{ fontSize: 32, marginBottom: 8, color: "var(--t3)" }}>↥</div>
                  <div style={{ fontSize: 13, fontWeight: 600, color: "var(--t0)", marginBottom: 4 }}>
                    Kéo thả hoặc click để chọn file
                  </div>
                  <div style={{ fontSize: 10.5, color: "var(--t2)" }}>
                    Hỗ trợ: CSV · XLSX · OFX · Max 50 MB
                  </div>
                  <input type="file" accept=".csv,.xlsx,.ofx" style={{ display: "none" }}
                    onChange={(e) => onFile(e.target.files?.[0])} />
                </label>
                <div style={{ marginTop: 12, fontSize: 10, color: "var(--t3)", textAlign: "center" }}>
                  SHA-256 được tính khi tải lên · Phát hiện duplicate file tự động
                </div>
              </div>
            </div>
          )}

          {/* step 2 — mapping */}
          {step === 2 && (
            <div className="pn">
              <div className="pn-h">
                <div className="pn-t">Bước 2 · Map cột</div>
                <span className="pn-st">9 cột CSV → 9 trường nội bộ</span>
                <div className="pn-act">
                  <button className="bt xs ghost">↻ Reset</button>
                  <button className="bt xs">💾 Lưu thành template</button>
                </div>
              </div>
              <table className="tb-tbl">
                <thead>
                  <tr>
                    <th>CỘT CSV</th>
                    <th>MẪU GIÁ TRỊ</th>
                    <th>→</th>
                    <th>TRƯỜNG NỘI BỘ</th>
                    <th>KIỂU</th>
                    <th>TRẠNG THÁI</th>
                  </tr>
                </thead>
                <tbody>
                  {COLUMN_MAP.map((col) => (
                    <tr key={col.csv}>
                      <td className="ref">{col.csv}</td>
                      <td className="muted">{col.sample}</td>
                      <td style={{ color: "var(--t3)" }}>→</td>
                      <td>
                        <select className="fld-i" style={{ padding: "3px 6px", width: "auto" }} defaultValue={col.target}>
                          <option value={col.target}>{col.target}</option>
                        </select>
                      </td>
                      <td><span className="chip s">{col.type}</span></td>
                      <td>
                        {col.warn
                          ? <span className="chip p">⚠ CHECK</span>
                          : <span className="chip m">✓ OK</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <div style={{ padding: "12px 14px", borderTop: "1px solid var(--border)", display: "flex", gap: 8, justifyContent: "flex-end" }}>
                <button className="bt" onClick={() => setStep(1)}>‹ Quay lại</button>
                <button className="bt dark" onClick={() => setStep(3)}>Xem trước dữ liệu →</button>
              </div>
            </div>
          )}

          {/* step 3 — preview */}
          {step === 3 && (
            <div className="pn">
              <div className="pn-h">
                <div className="pn-t">Bước 3 · Xem trước</div>
                <span className="pn-st">320 dòng · 0 lỗi · 8 nghi ngờ trùng</span>
                <div className="pn-act">
                  <span className="pn-tag warn">8 DUPLICATE?</span>
                </div>
              </div>
              <table className="tb-tbl">
                <thead>
                  <tr>
                    <th>#</th>
                    <th>REF</th>
                    <th>NGÀY</th>
                    <th className="num">SỐ TIỀN</th>
                    <th>MÔ TẢ</th>
                    <th>LOẠI</th>
                    <th>TRẠNG THÁI</th>
                  </tr>
                </thead>
                <tbody>
                  {PREVIEW_ROWS.map((row, i) => (
                    <tr key={i} style={row.dup ? { background: "#fffbea" } : {}}>
                      <td className="muted">{i + 1}</td>
                      <td className="ref">{row.ref}</td>
                      <td className="muted">{row.date}</td>
                      <td className="num">{row.amt}</td>
                      <td className="muted" style={{ maxWidth: 180, overflow: "hidden", textOverflow: "ellipsis" }}>{row.desc}</td>
                      <td><span className={"chip " + (row.dir === "CREDIT" ? "m" : "d")}>{row.dir}</span></td>
                      <td>
                        {row.dup && row.warn
                          ? <span className="chip p">⚠ DUPLICATE?</span>
                          : row.dup
                          ? <span className="chip p">DUP REF</span>
                          : <span className="chip m">✓ OK</span>}
                      </td>
                    </tr>
                  ))}
                  <tr>
                    <td colSpan={7} className="muted" style={{ textAlign: "center", padding: 10 }}>
                      ... 315 dòng tiếp theo
                    </td>
                  </tr>
                </tbody>
              </table>
              <div style={{ padding: "12px 14px", borderTop: "1px solid var(--border)", display: "flex", gap: 8, justifyContent: "flex-end" }}>
                <button className="bt" onClick={() => setStep(2)}>‹ Quay lại</button>
                <button className="bt dark" onClick={doImport}>Nhập & chạy đối soát →</button>
              </div>
            </div>
          )}

          {/* step 4 — importing */}
          {step === 4 && (
            <div className="pn">
              <div className="pn-h">
                <div className="pn-t">Bước 4 · Đang nhập dữ liệu</div>
                <span className={"pn-tag " + (progress === 100 ? "live" : "info")}>{progress === 100 ? "HOÀN TẤT" : "ĐANG CHẠY"}</span>
              </div>
              <div style={{ padding: 24 }}>
                <div style={{ marginBottom: 12, fontSize: 11, color: "var(--t1)" }}>
                  {progress < 100 ? `Đang xử lý... ${progress}%` : "✓ Nhập thành công · 320 dòng"}
                </div>
                <div className="mb-bar" style={{ height: 10 }}>
                  <div className="mb-fill" style={{ width: progress + "%", transition: "width .2s" }} />
                </div>
                {progress === 100 && (
                  <div style={{ marginTop: 16 }}>
                    <div className="r gap-2" style={{ marginBottom: 12 }}>
                      <div className="pn" style={{ flex: 1, padding: "12px 14px" }}>
                        <div className="tiny">Đã nhập</div>
                        <div className="kpi-v" style={{ fontSize: 22 }}>320</div>
                      </div>
                      <div className="pn" style={{ flex: 1, padding: "12px 14px" }}>
                        <div className="tiny">Đã khớp</div>
                        <div className="kpi-v" style={{ fontSize: 22, color: "var(--green-d)" }}>308</div>
                      </div>
                      <div className="pn" style={{ flex: 1, padding: "12px 14px" }}>
                        <div className="tiny">Cần xử lý</div>
                        <div className="kpi-v" style={{ fontSize: 22, color: "var(--amber-d)" }}>12</div>
                      </div>
                    </div>
                    <button className="bt dark" style={{ width: "100%" }}
                      onClick={() => window.location.href = "/finance/reconciliation"}>
                      Mở Worklist để xử lý →
                    </button>
                  </div>
                )}
              </div>
            </div>
          )}
        </div>

        {/* RIGHT — history + tips */}
        <div className="c gap-3">
          <div className="pn">
            <div className="pn-h"><div className="pn-t">Lịch sử import gần đây</div></div>
            <div className="c">
              {[
                { bank: "VCB", file: "VCB_15012024.csv", rows: 320, rate: "97.3%", time: "09:31 · hôm nay", ok: true },
                { bank: "CTB", file: "CTB_14012024.csv", rows: 87, rate: "94.3%", time: "18:44 · hôm qua", ok: true },
                { bank: "BNB", file: "BNB_14012024.csv", rows: 142, rate: "95.1%", time: "23:00 · hôm qua", ok: false },
              ].map((h) => (
                <div key={h.file} className="r aic gap-3" style={{ padding: "10px 14px", borderBottom: "1px solid var(--border)" }}>
                  <div style={{ width: 32, height: 32, borderRadius: 3, background: "var(--bg2)", border: "1px solid var(--border)", display: "flex", alignItems: "center", justifyContent: "center", fontSize: 9, fontWeight: 700, color: "var(--t1)" }}>
                    {h.bank}
                  </div>
                  <div className="f1" style={{ minWidth: 0 }}>
                    <div style={{ fontSize: 11, fontWeight: 500, color: "var(--t0)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{h.file}</div>
                    <div style={{ fontSize: 9.5, color: "var(--t3)" }}>{h.rows} dòng · {h.time}</div>
                  </div>
                  <span className={"chip " + (h.ok ? "m" : "p")}>{h.rate}</span>
                </div>
              ))}
            </div>
          </div>

          <div className="pn">
            <div className="pn-h"><div className="pn-t">Hỗ trợ định dạng</div></div>
            <div className="p4 c gap-2" style={{ fontSize: 10.5 }}>
              {[
                { bank: "VCB", desc: "Schema v2.1 · 9 cột chuẩn · UTF-8" },
                { bank: "Citibank", desc: "Schema intl · settlement T+1 · USD" },
                { bank: "Binance", desc: "API REST / CSV export · USDT/BTC" },
                { bank: "MoMo", desc: "Webhook / file đối soát daily" },
                { bank: "Tùy chỉnh", desc: "Cấu hình column mapping thủ công" },
              ].map((f) => (
                <div key={f.bank} className="r aic gap-2" style={{ padding: "7px 0", borderBottom: "1px solid var(--border)" }}>
                  <span style={{ fontWeight: 600, color: "var(--t0)", fontSize: 11, width: 70 }}>{f.bank}</span>
                  <span style={{ color: "var(--t2)", fontSize: 10 }}>{f.desc}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </>
  );
}

function StepItem({ n, t, s, done, cur, last }: { n: number; t: string; s: string; done?: boolean; cur?: boolean; last?: boolean }) {
  return (
    <div className="r aic f1" style={{ position: "relative" }}>
      <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 6, flex: 1 }}>
        <div style={{
          width: 28, height: 28, borderRadius: "50%", display: "flex", alignItems: "center", justifyContent: "center",
          fontSize: 11, fontWeight: 700,
          background: done ? "var(--green)" : cur ? "#0b1220" : "var(--bg2)",
          color: done ? "#fff" : cur ? "#fff" : "var(--t3)",
          border: cur ? "2px solid #0b1220" : "2px solid " + (done ? "var(--green)" : "var(--border)"),
        }}>
          {done ? "✓" : n}
        </div>
        <div style={{ fontSize: 10, fontWeight: cur ? 600 : 400, color: cur ? "var(--t0)" : done ? "var(--green-d)" : "var(--t3)", textAlign: "center" }}>
          {t}
        </div>
        {s && <div style={{ fontSize: 9, color: "var(--t3)", textAlign: "center", maxWidth: 120 }}>{s}</div>}
      </div>
      {!last && (
        <div style={{ flex: 1, height: 1, background: done ? "var(--green)" : "var(--border)", margin: "0 4px", marginTop: -18 }} />
      )}
    </div>
  );
}
