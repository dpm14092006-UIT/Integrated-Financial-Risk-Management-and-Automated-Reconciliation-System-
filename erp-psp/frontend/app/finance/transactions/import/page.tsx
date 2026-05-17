"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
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

interface ImportJob {
  job_id: string;
  status: "QUEUED" | "RUNNING" | "COMPLETED" | "FAILED";
  phase: string;
  file_name: string;
  import_batch_id: string;
  parquet_rows: number;
  imported: number;
  skipped: number;
  progress: number;
  message?: string | null;
  result?: ImportResult | null;
}

function signalImportProgress(job: ImportJob) {
  const payload = JSON.stringify({
    job_id: job.job_id,
    status: job.status,
    phase: job.phase,
    imported: job.imported,
    skipped: job.skipped,
    parquet_rows: job.parquet_rows,
    at: Date.now(),
  });
  window.localStorage.setItem("ifrmars:transactions:import-progress", payload);
  window.dispatchEvent(new CustomEvent("ifrmars:transactions:import-progress", { detail: job }));
}

export default function TransactionImportPage() {
  const [file, setFile] = useState<File | null>(null);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [job, setJob] = useState<ImportJob | null>(null);
  const [error, setError] = useState<string | null>(null);

  const onFile = useCallback((selected?: File) => {
    setFile(selected ?? null);
    setResult(null);
    setJob(null);
    setError(null);
  }, []);

  const pollJob = useCallback(async (jobId: string) => {
    for (;;) {
      await new Promise((resolve) => setTimeout(resolve, 1000));
      const resp = await fetch(`/api/v1/transactions/imports/${jobId}`, { cache: "no-store" });
      const payload = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(payload.detail ?? `HTTP ${resp.status}`);
      const nextJob = payload as ImportJob;
      setJob(nextJob);
      signalImportProgress(nextJob);
      if (nextJob.status === "COMPLETED") {
        const finalResult = nextJob.result;
        if (finalResult) {
          setResult(finalResult);
          window.localStorage.setItem(
            "ifrmars:transactions:last-import",
            JSON.stringify({ imported: finalResult.imported ?? 0, at: Date.now() })
          );
        }
        return;
      }
      if (nextJob.status === "FAILED") {
        throw new Error(nextJob.message ?? "Import job failed");
      }
    }
  }, []);

  const doImport = useCallback(async () => {
    if (!file) return;
    setLoading(true);
    setError(null);
    setResult(null);
    setJob(null);
    try {
      const form = new FormData();
      form.append("file", file);
      const resp = await fetch("/api/v1/transactions/import-csv", {
        method: "POST",
        body: form,
      });
      const payload = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(payload.detail ?? `HTTP ${resp.status}`);
      const startedJob = payload as ImportJob;
      setJob(startedJob);
      signalImportProgress(startedJob);
      await pollJob(startedJob.job_id);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [file, pollJob]);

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
          <Link className="bt blue" href="/executive/transaction-monitor?scope=imported">
            Mở Transaction Monitor <ArrowRight size={14} />
          </Link>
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
                  {loading ? "Đang chạy nền..." : "Import & chạy AI engine"}
                </button>
              </div>
            )}

            {job && (
              <div style={{ marginTop: 16, border: "1px solid var(--border)", borderRadius: 8, padding: 12, background: "var(--bg1)" }}>
                <div style={{ display: "flex", justifyContent: "space-between", gap: 12, fontSize: 12, color: "var(--muted)", marginBottom: 8 }}>
                  <span>{phaseLabel(job.phase)}</span>
                  <span>{Math.round(job.progress * 100)}%</span>
                </div>
                <div style={{ height: 8, borderRadius: 999, background: "var(--border)", overflow: "hidden" }}>
                  <div style={{ height: "100%", width: `${Math.max(2, Math.round(job.progress * 100))}%`, background: "var(--blue)", transition: "width .25s ease" }} />
                </div>
                <div style={{ marginTop: 8, color: "var(--muted)", fontSize: 12 }}>
                  {job.message ?? `${job.imported + job.skipped}/${job.parquet_rows} dòng`}
                </div>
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
                <Metric label="CRITICAL compliance" value={result.critical_cfo_review} tone="red" />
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

function phaseLabel(phase: string) {
  const labels: Record<string, string> = {
    queued: "Đã nhận file",
    importing: "Đang import giao dịch",
    scoring: "Đang scoring AI theo batch",
    completed: "Hoàn tất",
    failed: "Lỗi import",
  };
  return labels[phase] ?? phase;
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
  link.download = `transaction_import_random_500_${Date.now()}_${randomToken(4)}.csv`;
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
  const banks = ["VCB", "CTB", "TCB", "ACB", "MOMO", "ZALOPAY", "BINANCE"];
  const merchants = Array.from({ length: 36 }, (_, index) => `MRC${String(index + 1).padStart(3, "0")}`);
  const lowCount = randomInt(210, 290);
  const mediumCount = randomInt(80, 150);
  const highCount = randomInt(45, 95);
  const criticalCount = Math.max(10, 500 - lowCount - mediumCount - highCount);
  const levels = shuffle([
    ...Array(lowCount).fill("LOW"),
    ...Array(mediumCount).fill("MEDIUM"),
    ...Array(highCount).fill("HIGH"),
    ...Array(criticalCount).fill("CRITICAL"),
  ]).slice(0, 500);
  while (levels.length < 500) levels.push(weightedRiskLevel());
  const now = new Date();
  const batchId = `${now.getTime().toString(36).toUpperCase()}${randomToken(6)}`;
  const rows = levels.map((level, index) => {
    const rowNo = index + 1;
    const txnDate = new Date(now.getTime() - randomInt(1, 72 * 60) * 60_000);
    const bank = pick(banks);
    const merchant = pick(merchants);
    const direction = Math.random() < 0.52 ? "INBOUND" : "OUTBOUND";
    const txnType = pickByLevel(level);
    const base = riskProfile(level);
    return [
      `IMP-${batchId}-${String(rowNo).padStart(4, "0")}-${randomToken(3)}`,
      txnDate.toISOString().slice(0, 19),
      txnDate.toISOString().slice(0, 10),
      base.amount,
      base.currency,
      base.channel,
      direction,
      txnType,
      bank,
      `${randomInt(100000000000, 999999999999)}`,
      merchant,
      level,
      `browser_generated_random_500_${batchId}`,
      `Customer ${randomInt(1000, 9999)}`,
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

function riskProfile(level: string) {
  const profiles = {
    LOW: () => ({
      amount: randomInt(250_000, 45_000_000),
      currency: "VND",
      channel: pick(["FIAT", "EWALLET"]),
      fanOut: randomFloat(0.01, 0.16),
      freq: randomFloat(0.5, 2.2),
      cross: "false",
      scenario: pick(["NORMAL", "SMALL_MERCHANT_SETTLEMENT", "REGULAR_PAYMENT"]),
      format: pick(["BANK_TRANSFER", "EWALLET_SETTLEMENT", "CARD_SETTLEMENT"]),
    }),
    MEDIUM: () => ({
      amount: randomInt(150_000_000, 1_900_000_000),
      currency: pick(["VND", "USD"]),
      channel: pick(["FIAT", "EWALLET"]),
      fanOut: randomFloat(0.22, 0.48),
      freq: randomFloat(2.4, 5.8),
      cross: Math.random() < 0.18 ? "true" : "false",
      scenario: pick(["ROUND_AMOUNT", "NEW_COUNTERPARTY", "VELOCITY_SPIKE"]),
      format: pick(["CARD_SETTLEMENT", "BULK_PAYOUT", "BANK_TRANSFER"]),
    }),
    HIGH: () => ({
      amount: randomInt(2_000_000_000, 8_500_000_000),
      currency: pick(["VND", "USD"]),
      channel: pick(["FIAT", "CRYPTO"]),
      fanOut: randomFloat(0.55, 0.76),
      freq: randomFloat(6.0, 10.5),
      cross: Math.random() < 0.5 ? "true" : "false",
      scenario: pick(["FAN_OUT", "STRUCTURING", "HIGH_VALUE_CROSS_BORDER"]),
      format: pick(["BULK_PAYOUT", "WIRE_TRANSFER", "CRYPTO_TRANSFER"]),
    }),
    CRITICAL: () => ({
      amount: randomInt(9_000_000_000, 25_000_000_000),
      currency: pick(["VND", "USD", "USDT"]),
      channel: pick(["FIAT", "CRYPTO"]),
      fanOut: randomFloat(0.78, 0.98),
      freq: randomFloat(11.0, 20.0),
      cross: "true",
      scenario: pick(["SANCTIONS_HIT", "BLACKLIST_COUNTERPARTY", "CRYPTO_CROSS_BORDER", "FRAUD_RING"]),
      format: pick(["CRYPTO_TRANSFER", "WIRE_TRANSFER", "BULK_PAYOUT"]),
    }),
  } as const;
  return profiles[level as keyof typeof profiles]();
}

function pickByLevel(level: string) {
  if (level === "LOW") return pick(["NORMAL", "SETTLEMENT"]);
  if (level === "MEDIUM") return pick(["NORMAL", "SETTLEMENT", "FEE"]);
  if (level === "HIGH") return pick(["NORMAL", "REFUND", "CHARGEBACK"]);
  return pick(["CHARGEBACK", "REVERSAL", "REFUND"]);
}

function weightedRiskLevel() {
  const roll = Math.random();
  if (roll < 0.52) return "LOW";
  if (roll < 0.78) return "MEDIUM";
  if (roll < 0.93) return "HIGH";
  return "CRITICAL";
}

function pick<T>(items: T[]) {
  return items[randomInt(0, items.length - 1)];
}

function shuffle<T>(items: T[]) {
  const copy = [...items];
  for (let index = copy.length - 1; index > 0; index -= 1) {
    const other = randomInt(0, index);
    [copy[index], copy[other]] = [copy[other], copy[index]];
  }
  return copy;
}

function randomInt(min: number, max: number) {
  return Math.floor(Math.random() * (max - min + 1)) + min;
}

function randomFloat(min: number, max: number) {
  return Number((Math.random() * (max - min) + min).toFixed(3));
}

function randomToken(length: number) {
  const alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
  const values = new Uint32Array(length);
  crypto.getRandomValues(values);
  return Array.from(values, (value) => alphabet[value % alphabet.length]).join("");
}
