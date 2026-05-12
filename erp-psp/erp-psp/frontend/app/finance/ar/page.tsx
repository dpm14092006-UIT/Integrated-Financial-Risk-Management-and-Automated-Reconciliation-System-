"use client";

import { useMemo } from "react";

import AmountDisplay from "../../../components/shared/AmountDisplay";
import ConfirmDialog from "../../../components/shared/ConfirmDialog";
import { Button } from "../../../components/ui/Button";
import { Invoice, useInvoices, useMarkPaid } from "../../../hooks/useAR";

const FALLBACK_INVOICES: Invoice[] = [
  { id: "inv-1", invoice_ref: "INV-PSP-001", merchant: "CÔNG TY TNHH FOODMART", merchant_id: "KH-0182", amount: 142_000_000, currency: "VND", due_date: "2026-02-02", status: "OVERDUE" },
  { id: "inv-2", invoice_ref: "INV-PSP-002", merchant: "CTY CP THIẾT BỊ HOÀNG GIA", merchant_id: "KH-0091", amount: 88_500_000, currency: "VND", due_date: "2026-03-01", status: "OVERDUE" },
  { id: "inv-3", invoice_ref: "INV-PSP-003", merchant: "LOTUS DIGITAL JSC", merchant_id: "KH-0255", amount: 65_300_000, currency: "VND", due_date: "2026-03-12", status: "SENT" },
  { id: "inv-4", invoice_ref: "INV-PSP-004", merchant: "VINA HOMECARE LTD", merchant_id: "KH-0044", amount: 47_200_000, currency: "VND", due_date: "2026-03-28", status: "OVERDUE" },
  { id: "inv-5", invoice_ref: "INV-PSP-005", merchant: "MEGA RETAIL VN", merchant_id: "KH-0312", amount: 38_900_000, currency: "VND", due_date: "2026-04-18", status: "SENT" },
  { id: "inv-6", invoice_ref: "INV-PSP-006", merchant: "Merchant Paid", merchant_id: "KH-0450", amount: 24_200_000, currency: "VND", due_date: "2026-05-02", status: "PAID" },
];

export default function FinanceAR() {
  const { data: remote = [], isLoading } = useInvoices();
  const data = remote.length ? remote : FALLBACK_INVOICES;

  const stats = useMemo(() => {
    const outstanding = data.filter((item) => item.status !== "PAID").reduce((sum, item) => sum + Number(item.amount), 0);
    const overdueItems = data.filter((item) => daysLate(item.due_date) > 0 && item.status !== "PAID");
    const overdue = overdueItems.reduce((sum, item) => sum + Number(item.amount), 0);
    const collected = data.filter((item) => item.status === "PAID").reduce((sum, item) => sum + Number(item.amount), 0);
    const badDebt = overdueItems.filter((item) => daysLate(item.due_date) > 90).reduce((sum, item) => sum + Number(item.amount), 0);
    return { outstanding, overdue, collected, badDebt, overdueItems };
  }, [data]);

  const aging = useMemo(() => {
    const buckets = [
      { b: "Chưa đến hạn", min: -Infinity, max: 0, c: "#9aa094" },
      { b: "0-30 ngày", min: 1, max: 30, c: "var(--green)" },
      { b: "31-60 ngày", min: 31, max: 60, c: "var(--blue)" },
      { b: "61-90 ngày", min: 61, max: 90, c: "var(--amber)" },
      { b: "> 90 ngày", min: 91, max: Infinity, c: "var(--red)" },
    ];
    const total = Math.max(stats.outstanding, 1);
    return buckets.map((bucket) => {
      const amt = data
        .filter((invoice) => invoice.status !== "PAID")
        .filter((invoice) => {
          const late = daysLate(invoice.due_date);
          return late >= bucket.min && late <= bucket.max;
        })
        .reduce((sum, invoice) => sum + Number(invoice.amount), 0);
      return { ...bucket, amt, p: Math.round((amt / total) * 100) };
    });
  }, [data, stats.outstanding]);

  const topOverdue = [...stats.overdueItems].sort((a, b) => daysLate(b.due_date) - daysLate(a.due_date)).slice(0, 5);

  return (
    <>
      <div className="ph">
        <div>
          <div className="ph-title">Phải thu khách hàng · AR aging</div>
          <div className="ph-sub">
            {stats.overdueItems.length} hóa đơn quá hạn · DSO 41 ngày · nhóm khách lớn chiếm phần chính công nợ. Có 3 hồ sơ cần ưu tiên xử lý.
          </div>
        </div>
        <div className="ph-act">
          <button className="bt ghost">Nhắc tự động</button>
          <button className="bt blue">+ Hóa đơn mới</button>
        </div>
      </div>

      <div className="erp-body two">
        <div className="c gap-3" style={{ minWidth: 0 }}>
          <div className="kpi-grid" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(165px,1fr))" }}>
            <Kpi l="Tổng phải thu" v={shortVnd(stats.outstanding)} sub={isLoading ? "đang đồng bộ" : "↓ 3% MoM"} />
            <Kpi l="Quá hạn" v={shortVnd(stats.overdue)} tone="amber" sub={`${stats.overdueItems.length} hóa đơn`} />
            <Kpi l="DSO" v="41 ngày" tone="green" sub="mục tiêu ≤ 45" up />
            <Kpi l="Khoản nợ xấu" v={shortVnd(stats.badDebt)} tone="red" sub="nhóm > 90 ngày" />
          </div>

          <div className="pn">
            <div className="pn-h"><div className="pn-t">Phân tuổi nợ · aging buckets</div><span className="pn-st">cập nhật realtime</span></div>
            <div className="p4 c gap-3">
              {aging.map((a) => (
                <div key={a.b}>
                  <div className="r aic jcsb" style={{ marginBottom: 5 }}>
                    <span style={{ fontSize: 11.5, color: "var(--t1)", fontWeight: 500 }}>{a.b}</span>
                    <span style={{ fontSize: 11, color: "var(--t0)", fontWeight: 600 }}>
                      <span className="mnum">{shortVnd(a.amt)}</span> <span className="t-mute2" style={{ fontWeight: 400 }}>· {a.p}%</span>
                    </span>
                  </div>
                  <div className="mb-bar"><div className="mb-fill" style={{ width: Math.max(a.p, 2) + "%", background: a.c }} /></div>
                </div>
              ))}
            </div>
          </div>

          <div className="pn">
            <div className="pn-h"><div className="pn-t">Top khách hàng quá hạn</div></div>
            <div className="table-scroll">
              <table className="tb-tbl">
                <thead><tr><th>Khách hàng</th><th>Mã KH</th><th className="num">Quá hạn</th><th className="num">Ngày trễ</th><th>Hành động</th></tr></thead>
                <tbody>
                  {topOverdue.map((invoice) => (
                    <ArRow key={invoice.id} invoice={invoice} />
                  ))}
                  {!topOverdue.length && (
                    <tr><td colSpan={5} style={{ padding: 28, textAlign: "center", color: "var(--t3)" }}>Không có hóa đơn quá hạn</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>

        <div className="c gap-3" style={{ minWidth: 0 }}>
          <div className="pn">
            <div className="pn-h"><div className="pn-t">Dòng tiền dự kiến 30 ngày</div></div>
            <div className="p4">
              <svg viewBox="0 0 280 100" style={{ width: "100%", height: 100 }}>
                <defs><linearGradient id="ar-cashflow" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="var(--green)" stopOpacity=".25" /><stop offset="100%" stopColor="var(--green)" stopOpacity="0" /></linearGradient></defs>
                <path d="M0,80 L20,70 L40,72 L60,55 L80,60 L100,48 L120,42 L140,30 L160,38 L180,28 L200,22 L220,30 L240,18 L260,12 L280,10 L280,100 L0,100 Z" fill="url(#ar-cashflow)" />
                <polyline points="0,80 20,70 40,72 60,55 80,60 100,48 120,42 140,30 160,38 180,28 200,22 220,30 240,18 260,12 280,10" fill="none" stroke="var(--green)" strokeWidth="1.8" />
              </svg>
              <div className="r jcsb" style={{ fontSize: 10, color: "var(--t3)", marginTop: 4 }}><span>Hôm nay</span><span>+15</span><span>+30</span></div>
              <div className="r aic jcsb" style={{ marginTop: 10 }}>
                <span className="tiny">Thu dự kiến</span>
                <span className="dnum" style={{ fontSize: 22, color: "var(--green-d)" }}>{shortVnd(stats.outstanding * 0.72)}</span>
              </div>
            </div>
          </div>

          <div className="pn">
            <div className="pn-h"><div className="pn-t">Trợ lý thu hồi</div><span className="pn-tag ai">AI</span></div>
            <div className="p4" style={{ fontSize: 11.5, color: "var(--t1)", lineHeight: 1.6 }}>
              Có <b style={{ color: "var(--red-d)" }}>{Math.min(3, stats.overdueItems.length)} khách hàng</b> trong nhóm rủi ro cao. Hệ thống đề xuất:
              <ul style={{ margin: "10px 0 0 18px", padding: 0, fontSize: 11.5 }}>
                <li style={{ marginBottom: 6 }}>Gửi <b>email nhắc lần 3</b> kèm khoản phạt 1%/tháng cho khách quá 90 ngày</li>
                <li style={{ marginBottom: 6 }}>Chuyển hồ sơ giá trị lớn sang luật sư nội bộ</li>
                <li>Đề xuất <b>chiết khấu 2%</b> nếu thanh toán trong 7 ngày</li>
              </ul>
              <button className="bt sm green" style={{ marginTop: 12, justifyContent: "center", width: "100%" }}>✓ Áp dụng đề xuất</button>
            </div>
          </div>

          <div className="hint">
            <span className="ico">ⓘ</span>
            <div>Trạng thái nhắc nợ được đồng bộ với journal posting khi hóa đơn chuyển sang đã thu.</div>
          </div>
        </div>
      </div>
    </>
  );
}

function Kpi({ l, v, sub, tone, up }: { l: string; v: string; sub?: React.ReactNode; tone?: string; up?: boolean }) {
  return (
    <div className={"kpi" + (tone ? " " + tone : "")}>
      <div className="kpi-bar" />
      <div className="kpi-l">{l}</div>
      <div className="kpi-v">{v}</div>
      {sub && <div className="kpi-s"><span className={up ? "kpi-up" : ""}>{sub}</span></div>}
    </div>
  );
}

function ArRow({ invoice }: { invoice: Invoice }) {
  const late = Math.max(0, daysLate(invoice.due_date));
  const risk = late > 90 ? "u" : late > 30 ? "p" : "m";
  return (
    <tr>
      <td style={{ fontWeight: 600, color: "var(--t0)" }}>{invoice.merchant ?? invoice.merchant_id}</td>
      <td className="ref">{invoice.merchant_id ?? invoice.invoice_ref}</td>
      <td className="num" style={{ color: "var(--red-d)", fontWeight: 600 }}>
        <AmountDisplay amount={invoice.amount} currency={invoice.currency} />
      </td>
      <td className="num"><span className={"chip " + risk}>{late}d</span></td>
      <td><InvoiceActions invoice={invoice} /></td>
    </tr>
  );
}

function InvoiceActions({ invoice }: { invoice: Invoice }) {
  const markPaid = useMarkPaid(invoice.id);
  if (invoice.status === "DRAFT") return <Button size="sm" variant="secondary">Gửi</Button>;
  if (invoice.status === "OVERDUE") return <Button size="sm" variant="danger">Nhắc nợ</Button>;
  if (invoice.status === "SENT" || invoice.status === "PARTIAL") {
    return (
      <ConfirmDialog
        trigger={<Button size="sm" variant="primary">Đã thu</Button>}
        title="Xác nhận đã thu"
        description="Hóa đơn sẽ chuyển sang trạng thái PAID và backend post journal qua ledger service."
        onConfirm={() => markPaid.mutateAsync()}
        isLoading={markPaid.isPending}
      />
    );
  }
  return <span className="chip m">Hoàn tất</span>;
}

function daysLate(dueDate: string) {
  const due = new Date(`${dueDate}T00:00:00`).getTime();
  const now = new Date("2026-05-11T00:00:00").getTime();
  return Math.floor((now - due) / 86_400_000);
}

function shortVnd(value: number) {
  const abs = Math.abs(value);
  if (abs >= 1_000_000_000) return `₫ ${(value / 1_000_000_000).toLocaleString("vi-VN", { maximumFractionDigits: 2 })} tỷ`;
  if (abs >= 1_000_000) return `₫ ${(value / 1_000_000).toLocaleString("vi-VN", { maximumFractionDigits: 1 })} tr`;
  return `₫ ${value.toLocaleString("vi-VN")}`;
}
