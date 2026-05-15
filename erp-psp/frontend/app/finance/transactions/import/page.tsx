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
          <button className="bt ghost" type="button" onClick={downloadGeneratedCsv}>
            <Download size={14} /> Tải file mẫu 500 dòng
          </button>
          <a className="bt blue" href="/executive/transaction-monitor">
            Mở Transaction Monitor <ArrowRight size={14} />
          </a>
        </div>
      </div>

      <div style={{ flex: 1, minHeight: 0, overflow: "auto", padding: "18px 18px 120px", display: "flex", flexDirection: "column", gap: 16 }}>
        <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1.35fr) minmax(360px, .95fr)", alignItems: "start", gap: 16 }}>
          <div className="pn" style={{ overflow: "visible" }}>
          <div className="pn-h"><div className="pn-t">Bước 1 · Chọn file CSV giao dịch</div></div>
          <div style={{ padding: 24 }}>
            <label style={{
              display: "block",
              border: "2px dashed var(--border2)",
              borderRadius: 8,
              minHeight: 180,
              padding: "34px 28px",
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

        <div className="pn" style={{ overflow: "visible" }}>
          <div className="pn-h"><div className="pn-t">Luồng xử lý nghiệp vụ</div></div>
          <div style={{ padding: 18, display: "grid", gap: 12 }}>
            <FlowStep title="1. Import CSV" text="Tạo transaction ở trạng thái PRE_SCREENING / ML_SCORING." />
            <FlowStep title="2. AI engine scoring" text="Gọi backend → AI engine /predict, fallback rule-based nếu engine unavailable." icon="ai" />
            <FlowStep title="3. Routing tự động" text="LOW → RESOLVED; MEDIUM → Finance worklist; HIGH/CRITICAL → CFO_REVIEW." />
            <FlowStep title="4. Monitor" text="Theo dõi kết quả tại Transaction Monitor và Risk Review." />
          </div>
        </div>
        </div>

        {result && (
          <div className="pn" style={{ marginBottom: 40, overflow: "visible" }}>
            <div className="pn-h"><div className="pn-t">Kết quả import</div></div>
            <div style={{ padding: 18 }}>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", gap: 10 }}>
                <Metric label="Imported" value={result.imported} tone="green" />
                <Metric label="Skipped" value={result.skipped} tone="amber" />
                <Metric label="LOW auto" value={result.low_auto_approved} tone="green" />
                <Metric label="MEDIUM finance" value={result.medium_finance_review} tone="blue" />
                <Metric label="HIGH CFO" value={result.high_cfo_review} tone="amber" />
                <Metric label="CRITICAL CFO" value={result.critical_cfo_review} tone="red" />
              </div>
              <div style={{ marginTop: 16, display: "flex", gap: 10, alignItems: "center", color: result.imported > 0 ? "var(--green)" : "#a16207", fontSize: 13, lineHeight: 1.5 }}>
                {result.imported > 0 ? <CheckCircle2 size={16} /> : <AlertTriangle size={16} />}
                {result.imported > 0
                  ? "Import hoàn tất. Mở Transaction Monitor để kiểm tra phân loại AI."
                  : "Không có dòng mới được import. File này có thể đã được import trước đó; tải file mẫu mới hoặc đổi txn_ref để test lại."}
              </div>
              {result.errors.length > 0 && (
                <div style={{ marginTop: 14, color: "var(--muted)", fontSize: 12, maxHeight: 160, overflow: "auto", lineHeight: 1.55 }}>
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

function downloadGeneratedCsv() {
  const csv = generateTransactionCsv();
  const blob = new Blob(["\uFEFF", csv], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `transaction_import_500_${Date.now()}.csv`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

function generateTransactionCsv() {
  const headers = [
    "txn_ref",
    "txn_date",
    "value_date",
    "amount",
    "currency",
    "channel",
    "direction",
    "txn_type",
    "counterparty_bank",
    "counterparty_account",
    "merchant_code",
    "expected_risk_level",
    "source",
    "from_entity",
    "to_entity",
    "payment_format",
    "fan_out_ratio",
    "bank_pair_freq",
    "is_cross_border",
    "scenario",
    "classification",
  ];
  const banks = ["VCB", "CTB", "MOMO", "ZALOPAY", "BINANCE"];
  const levels = [
    ...Array(250).fill("LOW"),
    ...Array(125).fill("MEDIUM"),
    ...Array(85).fill("HIGH"),
    ...Array(40).fill("CRITICAL"),
  ];
  const now = new Date();
  const stamp = Date.now().toString().slice(-8);
  const rows = levels.map((level, index) => {
    const rowNo = index + 1;
    const txnDate = new Date(now.getTime() - rowNo * 37 * 60_000);
    const bank = banks[index % banks.length];
    const merchant = `MRC${String((index % 18) + 1).padStart(3, "0")}`;
    const direction = index % 2 === 0 ? "INBOUND" : "OUTBOUND";
    const base = {
      LOW: { amount: 2_000_000 + rowNo * 31_000, currency: "VND", channel: "FIAT", fanOut: 0.08, freq: 1.2, cross: "false", scenario: "NORMAL", format: "BANK_TRANSFER" },
      MEDIUM: { amount: 1_200_000_000 + rowNo * 1_000_000, currency: "VND", channel: "EWALLET", fanOut: 0.35, freq: 3.2, cross: "false", scenario: "ROUND_AMOUNT", format: "CARD_SETTLEMENT" },
      HIGH: { amount: 5_500_000_000 + rowNo * 2_000_000, currency: "VND", channel: "FIAT", fanOut: 0.62, freq: 8.5, cross: "false", scenario: "FAN_OUT", format: "BULK_PAYOUT" },
      CRITICAL: { amount: 12_000_000_000 + rowNo * 3_000_000, currency: rowNo % 3 === 0 ? "USDT" : "VND", channel: rowNo % 3 === 0 ? "CRYPTO" : "FIAT", fanOut: 0.86, freq: 12.0, cross: "true", scenario: rowNo % 2 === 0 ? "SANCTIONS_HIT" : "CRYPTO_CROSS_BORDER", format: "CRYPTO_TRANSFER" },
    }[level as "LOW" | "MEDIUM" | "HIGH" | "CRITICAL"];
    return [
      `IMP${stamp}${String(rowNo).padStart(4, "0")}`,
      txnDate.toISOString().slice(0, 19),
      txnDate.toISOString().slice(0, 10),
      base.amount,
      base.currency,
      base.channel,
      direction,
      rowNo % 11 === 0 ? "SETTLEMENT" : "NORMAL",
      bank,
      `${Math.floor(100000000000 + rowNo * 7919)}`,
      merchant,
      level,
      "browser_generated_test_500",
      `Customer ${1000 + rowNo}`,
      `Merchant ${merchant}`,
      base.format,
      base.fanOut,
      base.freq,
      base.cross,
      base.scenario,
      "TEST_IMPORT",
    ].join(",");
  });
  return [headers.join(","), ...rows].join("\n");
}
