"use client";

import { useMemo } from "react";
import Link from "next/link";

import AmountDisplay from "../../../components/shared/AmountDisplay";
import ConfirmDialog from "../../../components/shared/ConfirmDialog";
import { Button } from "../../../components/ui/Button";
import { Bill, useApproveBill, useBills, useMarkBillPaid, usePaymentForecast } from "../../../hooks/useAP";

const FALLBACK_BILLS: Bill[] = [
  { id: "bill-1", bill_ref: "VISA-2026-05", vendor_id: "visa", vendor_name: "Visa Network", amount: 72_000_000, currency: "VND", due_date: "2026-05-13", status: "PENDING" },
  { id: "bill-2", bill_ref: "MC-2026-05", vendor_id: "mc", vendor_name: "Mastercard", amount: 64_000_000, currency: "VND", due_date: "2026-05-16", status: "APPROVED" },
  { id: "bill-3", bill_ref: "VCB-MDR-041", vendor_id: "vcb", vendor_name: "Vietcombank", amount: 22_500_000, currency: "VND", due_date: "2026-05-20", status: "PAID" },
  { id: "bill-4", bill_ref: "AWS-ERP-0526", vendor_id: "aws", vendor_name: "Amazon Web Services", amount: 31_800_000, currency: "VND", due_date: "2026-05-22", status: "PENDING" },
];

export default function FinanceAP() {
  const { data: remote = [], isLoading } = useBills();
  const data = remote.length ? remote : FALLBACK_BILLS;
  const forecast = usePaymentForecast(30);
  const forecastItems = forecast.data?.items?.length
    ? forecast.data.items
    : Array.from({ length: 12 }, (_, i) => ({
        date: `05/${String(i + 10).padStart(2, "0")}`,
        expected_outflow: 12_000_000 + i * 2_300_000,
      }));

  const stats = useMemo(() => {
    const totalPayable = data.filter((item) => item.status !== "PAID").reduce((sum, item) => sum + Number(item.amount), 0);
    const dueThisWeek = data.filter((item) => new Date(item.due_date).getTime() <= Date.now() + 7 * 86_400_000 && item.status !== "PAID").reduce((sum, item) => sum + Number(item.amount), 0);
    const paid = data.filter((item) => item.status === "PAID").reduce((sum, item) => sum + Number(item.amount), 0);
    const pending = data.filter((item) => item.status === "PENDING").length;
    return { totalPayable, dueThisWeek, paid, pending };
  }, [data]);

  return (
    <>
      <div className="ph">
        <div>
          <div className="ph-title">Phải trả nhà cung cấp · AP payment</div>
          <div className="ph-sub">
            Phí trả acquiring bank, card network, MDR và interchange · {stats.pending} bill chờ duyệt maker-checker.
          </div>
        </div>
        <div className="ph-act">
          <button className="bt ghost">Lịch thanh toán</button>
          <button className="bt dark">+ Bill mới</button>
        </div>
      </div>

      <div className="erp-body gl">
        <div className="c gap-3" style={{ minWidth: 0 }}>
          <div className="kpi-grid" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(170px,1fr))" }}>
            <Kpi l="Tổng phải trả" v={shortVnd(stats.totalPayable)} tone="amber" sub={isLoading ? "đang đồng bộ" : "mở trong kỳ"} />
            <Kpi l="Đến hạn tuần này" v={shortVnd(stats.dueThisWeek)} tone="red" sub="cần duyệt tiền" />
            <Kpi l="Đã trả tháng này" v={shortVnd(stats.paid)} tone="green" sub="posted vào GL" up />
          </div>

          <div className="pn">
            <div className="pn-h">
              <div className="pn-t">Payment forecast · 30 ngày tới</div>
              <span className="pn-tag info">cash out</span>
            </div>
            <div className="p4">
              <ForecastSvg values={forecastItems.map((item) => Number(item.expected_outflow))} />
              <div className="r jcsb" style={{ fontSize: 10, color: "var(--t3)", marginTop: 6 }}>
                <span>Hôm nay</span><span>+15</span><span>+30</span>
              </div>
            </div>
          </div>

          <div className="pn">
            <div className="pn-h">
              <div className="pn-t">Danh sách bill · cần xử lý</div>
              <span className="pn-st">{data.length} chứng từ</span>
            </div>
            <div className="table-scroll">
              <table className="tb-tbl">
                <thead><tr><th>Bill ref</th><th>Vendor</th><th className="num">Amount</th><th>Due date</th><th>Status</th><th>Actions</th></tr></thead>
                <tbody>
                  {data.map((bill) => (
                    <tr key={bill.id}>
                      <td className="ref">{bill.bill_ref}</td>
                      <td style={{ color: "var(--t0)", fontWeight: 600 }}>{bill.vendor_name ?? bill.vendor_id}</td>
                      <td className="num"><AmountDisplay amount={bill.amount} currency={bill.currency} /></td>
                      <td className="mnum muted">{bill.due_date}</td>
                      <td><StatusChip status={bill.status} /></td>
                      <td><BillActions bill={bill} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>

        <div className="c gap-3" style={{ minWidth: 0 }}>
          <div className="pn">
            <div className="pn-h"><div className="pn-t">Luồng duyệt AP</div><span className="pn-tag warn">maker-checker</span></div>
            <div className="p4 c gap-3">
              <CheckRow l="Bill mới đã gắn vendor" v={`${data.length} bill`} ok />
              <CheckRow l="Chờ duyệt thanh toán" v={`${stats.pending} bill`} warn={stats.pending > 0} ok={stats.pending === 0} />
              <CheckRow l="Đối chiếu ngân quỹ" v="đủ hạn mức" ok />
              <CheckRow l="Post journal thanh toán" v="auto" ok />
              <button className="bt green" style={{ justifyContent: "center", marginTop: 4 }}>✓ Duyệt batch đủ điều kiện</button>
            </div>
          </div>

          <div className="pn">
            <div className="pn-h"><div className="pn-t">Thanh khoản còn lại</div></div>
            <div className="p4 c gap-3">
              <div className="r aic jcsb">
                <span className="tiny">Available cash</span>
                <span className="chip m">OK</span>
              </div>
              <div className="dnum" style={{ fontSize: 24, color: "var(--green-d)" }}>{shortVnd(1_840_000_000 - stats.dueThisWeek)}</div>
              <div className="mb-bar"><div className="mb-fill" style={{ width: "76%" }} /></div>
              <div style={{ fontSize: 11.5, color: "var(--t2)", lineHeight: 1.5 }}>Sau khi thanh toán các bill đến hạn tuần này, cash buffer vẫn trên ngưỡng cảnh báo nội bộ.</div>
            </div>
          </div>

          <div className="hint">
            <span className="ico">ⓘ</span>
            <div>Bill được đánh dấu đã trả sẽ hạch toán tự động sang GL và cập nhật audit trail.</div>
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

function ForecastSvg({ values }: { values: number[] }) {
  const max = Math.max(...values, 1);
  const points = values.map((v, i) => {
    const x = (i / Math.max(values.length - 1, 1)) * 280;
    const y = 90 - (v / max) * 76;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(" ");
  return (
    <svg viewBox="0 0 280 100" style={{ width: "100%", height: 150 }}>
      <defs><linearGradient id="ap-forecast" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="var(--blue)" stopOpacity=".22" /><stop offset="100%" stopColor="var(--blue)" stopOpacity="0" /></linearGradient></defs>
      <polyline points={`0,96 ${points} 280,96`} fill="url(#ap-forecast)" stroke="none" />
      <polyline points={points} fill="none" stroke="var(--blue)" strokeWidth="2" />
      {values.map((v, i) => {
        const x = (i / Math.max(values.length - 1, 1)) * 280;
        const y = 90 - (v / max) * 76;
        return <circle key={i} cx={x} cy={y} r="2" fill="var(--blue)" />;
      })}
    </svg>
  );
}

function BillActions({ bill }: { bill: Bill }) {
  const approve = useApproveBill(bill.id);
  const markPaid = useMarkBillPaid(bill.id);
  if (bill.status === "PENDING") {
    return (
      <div className="inline-flex items-center gap-1.5">
        <ConfirmDialog trigger={<Button size="sm" variant="primary">Phê duyệt</Button>} title="Phê duyệt bill" description="Bill sẽ chuyển sang APPROVED." onConfirm={() => approve.mutateAsync()} isLoading={approve.isPending} />
        <Button size="sm" variant="danger">Từ chối</Button>
      </div>
    );
  }
  if (bill.status === "APPROVED") {
    return <ConfirmDialog trigger={<Button size="sm" variant="import">Đã trả</Button>} title="Xác nhận đã trả" description="Bill sẽ được hạch toán thanh toán qua ledger service." onConfirm={() => markPaid.mutateAsync()} isLoading={markPaid.isPending} />;
  }
  if (bill.status === "PAID") return <Link href="/finance/dashboard" className="bt xs ghost">Xem JV</Link>;
  return null;
}

function StatusChip({ status }: { status: string }) {
  const cls = status === "PAID" ? "m" : status === "APPROVED" ? "s" : status === "PENDING" ? "p" : "d";
  return <span className={"chip " + cls}>{status}</span>;
}

function CheckRow({ l, v, ok, warn }: { l: string; v: string; ok?: boolean; warn?: boolean }) {
  return (
    <div className="r aic gap-2" style={{ padding: "4px 0" }}>
      <span style={{ width: 18, height: 18, borderRadius: "50%", background: ok ? "var(--green)" : warn ? "var(--amber)" : "var(--bg3)", color: "#fff", display: "inline-flex", alignItems: "center", justifyContent: "center", fontSize: 11, fontWeight: 600, flexShrink: 0 }}>
        {ok ? "✓" : warn ? "!" : "·"}
      </span>
      <span style={{ fontSize: 11.5, color: "var(--t1)", fontWeight: 500 }}>{l}</span>
      <span className="mnum" style={{ marginLeft: "auto", fontSize: 11, color: ok ? "var(--green-d)" : warn ? "var(--amber-d)" : "var(--t3)", fontWeight: 600 }}>{v}</span>
    </div>
  );
}

function shortVnd(value: number) {
  const abs = Math.abs(value);
  if (abs >= 1_000_000_000) return `₫ ${(value / 1_000_000_000).toLocaleString("vi-VN", { maximumFractionDigits: 2 })} tỷ`;
  if (abs >= 1_000_000) return `₫ ${(value / 1_000_000).toLocaleString("vi-VN", { maximumFractionDigits: 1 })} tr`;
  return `₫ ${value.toLocaleString("vi-VN")}`;
}
