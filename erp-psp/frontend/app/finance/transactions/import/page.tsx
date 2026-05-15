"use client";

import { useCallback, useState } from "react";
import { Upload, CheckCircle2, AlertTriangle, Download, Cpu, ArrowRight } from "lucide-react";

interface ImportResult {
  file_name: string;
  imported: number;
  skipped: number;
  low_auto_approved: number;
  medium_finance_review: number;
  high_cfo_review: number;
  critical_cfo_review: number;
  errors: string[];
  sample_refs: string[];
}

export default function TransactionImportPage() {
  const [file, setFile] = useState<File | null>(null);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  const onFile = useCallback((selected?: File) => {
    setFile(selected ?? null);
    setResult(null);
    setError(null);
  }, []);

  const doImport = useCallback(async () => {
    if (!file) return;
    setLoading(true);
    setError(null);
    setResult(null);
    try {
      const form = new FormData();
      form.append("file", file);
      const resp = await fetch("/api/v1/transactions/import-csv", {
        method: "POST",
        body: form,
      });
      const payload = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(payload.detail ?? `HTTP ${resp.status}`);
      setResult(payload as ImportResult);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [file]);

  return (
    <>
      <div className="ph">
        <div>
          <div className="ph-title">Import giao dịch</div>
          <div className="ph-sub">
            CSV · AI engine scoring · LOW tự duyệt · MEDIUM về Finance · HIGH/CRITICAL chuyển CFO
          </div>
        </div>
        <div className="ph-act">
          <a className="bt ghost" href="/samples/transaction_import_500.csv" download>
            <Download size={14} /> Tải file mẫu 500 dòng
          </a>
          <a className="bt blue" href="/executive/transaction-monitor">
            Mở Transaction Monitor <ArrowRight size={14} />
          </a>
        </div>
      </div>

      <div style={{ flex: 1, overflow: "auto", padding: 18, display: "grid", gridTemplateColumns: "1.4fr 1fr", gap: 14 }}>
        <div className="pn">
          <div className="pn-h"><div className="pn-t">Bước 1 · Chọn file CSV giao dịch</div></div>
          <div style={{ padding: 24 }}>
            <label style={{
              display: "block",
              border: "2px dashed var(--border2)",
              borderRadius: 8,
              padding: 42,
              textAlign: "center",
              cursor: "pointer",
              background: "var(--bg1)",
            }}>
              <Upload size={36} style={{ margin: "0 auto 14px", color: "var(--muted)" }} />
              <div style={{ fontWeight: 700, marginBottom: 6 }}>Kéo thả hoặc click để chọn CSV</div>
              <div style={{ color: "var(--muted)", fontSize: 13 }}>
                Cột bắt buộc: txn_ref, txn_date, amount, currency, channel, direction
              </div>
              <input
                type="file"
                accept=".csv,text/csv"
                style={{ display: "none" }}
                onChange={(e) => onFile(e.target.files?.[0])}
              />
            </label>

            {file && (
              <div style={{ marginTop: 16, display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12 }}>
                <div>
                  <div style={{ fontWeight: 700 }}>{file.name}</div>
                  <div style={{ color: "var(--muted)", fontSize: 12 }}>{(file.size / 1024).toFixed(1)} KB</div>
                </div>
                <button className="bt blue" onClick={() => void doImport()} disabled={loading}>
                  {loading ? "Đang import & scoring..." : "Import & chạy AI engine"}
                </button>
              </div>
            )}

            {error && (
              <div style={{ marginTop: 16, display: "flex", gap: 8, alignItems: "center", border: "1px solid #fecaca", background: "#fef2f2", color: "#b91c1c", borderRadius: 8, padding: 12, fontSize: 13 }}>
                <AlertTriangle size={16} /> {error}
              </div>
            )}
          </div>
        </div>

        <div className="pn">
          <div className="pn-h"><div className="pn-t">Luồng xử lý nghiệp vụ</div></div>
          <div style={{ padding: 18, display: "grid", gap: 12 }}>
            <FlowStep title="1. Import CSV" text="Tạo transaction ở trạng thái PRE_SCREENING / ML_SCORING." />
            <FlowStep title="2. AI engine scoring" text="Gọi backend → AI engine /predict, fallback rule-based nếu engine unavailable." icon="ai" />
            <FlowStep title="3. Routing tự động" text="LOW → RESOLVED; MEDIUM → Finance worklist; HIGH/CRITICAL → CFO_REVIEW." />
            <FlowStep title="4. Monitor" text="Theo dõi kết quả tại Transaction Monitor và Risk Review." />
          </div>
        </div>

        {result && (
          <div className="pn" style={{ gridColumn: "1 / -1" }}>
            <div className="pn-h"><div className="pn-t">Kết quả import</div></div>
            <div style={{ padding: 18 }}>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(6, 1fr)", gap: 10 }}>
                <Metric label="Imported" value={result.imported} tone="green" />
                <Metric label="Skipped" value={result.skipped} tone="amber" />
                <Metric label="LOW auto" value={result.low_auto_approved} tone="green" />
                <Metric label="MEDIUM finance" value={result.medium_finance_review} tone="blue" />
                <Metric label="HIGH CFO" value={result.high_cfo_review} tone="amber" />
                <Metric label="CRITICAL CFO" value={result.critical_cfo_review} tone="red" />
              </div>
              <div style={{ marginTop: 16, display: "flex", gap: 10, alignItems: "center", color: "var(--green)", fontSize: 13 }}>
                <CheckCircle2 size={16} /> Import hoàn tất. Mở Transaction Monitor để kiểm tra phân loại AI.
              </div>
              {result.errors.length > 0 && (
                <div style={{ marginTop: 14, color: "var(--muted)", fontSize: 12 }}>
                  {result.errors.slice(0, 8).map((err) => <div key={err}>• {err}</div>)}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </>
  );
}

function FlowStep({ title, text, icon }: { title: string; text: string; icon?: "ai" }) {
  return (
    <div style={{ display: "flex", gap: 10, alignItems: "flex-start" }}>
      <div style={{ width: 28, height: 28, borderRadius: 999, background: "var(--green-bg)", color: "var(--green)", display: "grid", placeItems: "center", flexShrink: 0 }}>
        {icon === "ai" ? <Cpu size={14} /> : <CheckCircle2 size={14} />}
      </div>
      <div>
        <div style={{ fontWeight: 700, fontSize: 13 }}>{title}</div>
        <div style={{ color: "var(--muted)", fontSize: 12, lineHeight: 1.5 }}>{text}</div>
      </div>
    </div>
  );
}

function Metric({ label, value, tone }: { label: string; value: number; tone: "green" | "amber" | "blue" | "red" }) {
  const color = tone === "green" ? "var(--green)" : tone === "amber" ? "#a16207" : tone === "blue" ? "#2563eb" : "#dc2626";
  return (
    <div style={{ border: "1px solid var(--border)", borderRadius: 8, padding: 12, background: "var(--bg1)" }}>
      <div style={{ color: "var(--muted)", fontSize: 11 }}>{label}</div>
      <div style={{ color, fontSize: 24, fontWeight: 800 }}>{value.toLocaleString("vi-VN")}</div>
    </div>
  );
}
