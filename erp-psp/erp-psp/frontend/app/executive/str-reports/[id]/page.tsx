"use client";

import Link from "next/link";
import { ArrowLeft, Download, Printer, Send } from "lucide-react";

import { Button } from "../../../../components/ui/Button";
import { Panel, PanelHead, PanelTag, PanelTitle } from "../../../../components/ui/Panel";
import StatusBadge from "../../../../components/shared/StatusBadge";
import AmountDisplay from "../../../../components/shared/AmountDisplay";

const FEATURES = [
  { feature: "velocity_1h", weight: 0.34, value: 10 },
  { feature: "txn_count_24h", weight: 0.28, value: 21 },
  { feature: "round_amount", weight: 0.19, value: 1 },
  { feature: "fan_out_ratio", weight: 0.12, value: 0.82 },
];

export default function STRReportDetail({ params }: { params: { id: string } }) {
  return (
    <>
      <div className="px-5 pt-4 pb-3 border-b border-cfo-border flex items-center gap-3">
        <Link href="/executive/str-reports" className="text-cfo-text2 hover:text-cfo-text0"><ArrowLeft size={16} /></Link>
        <div>
          <div className="font-display text-[16px] font-medium text-cfo-text0">STR Detail · {params.id}</div>
          <div className="text-[11px] text-cfo-text2 mt-0.5">Printable report with XAI and transaction timeline</div>
        </div>
        <div className="ml-auto flex gap-2">
          <Button theme="dark" variant="secondary"><Printer size={12} /> Print</Button>
          <Button theme="dark" variant="secondary"><Download size={12} /> PDF</Button>
          <Button theme="dark" variant="primary"><Send size={12} /> Submit</Button>
        </div>
      </div>

      <div className="p-5 grid grid-cols-[1fr_320px] gap-3">
        <main className="bg-white text-slate-900 rounded border border-cfo-border min-h-[720px] p-8 shadow-xl">
          <div className="border-b border-slate-200 pb-4 mb-5">
            <div className="font-display text-[20px] font-bold">SUSPICIOUS TRANSACTION REPORT</div>
            <div className="text-[11px] text-slate-500 mt-1">PSP ERP · AML Detection System · Report {params.id}</div>
          </div>

          <ReportSection title="A. Thông tin tổ chức báo cáo">
            <GridRow label="Tổ chức" value="PSP Vietnam Joint Stock Company" />
            <GridRow label="Người lập" value="demo@psp.vn" />
            <GridRow label="Ngày báo cáo" value="09/05/2026" />
          </ReportSection>
          <ReportSection title="B. Thông tin giao dịch đáng ngờ">
            <GridRow label="Transaction ID" value="TXN-9f2a1c" />
            <GridRow label="Số tiền" value={<AmountDisplay amount={490000} />} />
            <GridRow label="Merchant" value="Merchant A" />
            <GridRow label="Risk level" value={<StatusBadge status="CRITICAL" type="risk" />} />
          </ReportSection>
          <ReportSection title="C. Mô tả nghi ngờ">
            <p className="text-[12px] leading-6">
              Hệ thống phát hiện mô hình smurfing: 10 giao dịch dưới ngưỡng 500K trong 45 phút từ cùng counterparty account,
              kết hợp tần suất bất thường và số tiền tròn lặp lại.
            </p>
          </ReportSection>
          <ReportSection title="D. Hành động đã thực hiện">
            <p className="text-[12px] leading-6">
              Giao dịch được giữ trong queue giám sát, XAI evidence được đính kèm, và báo cáo STR đang chờ phê duyệt CFO.
            </p>
          </ReportSection>
        </main>

        <aside className="grid gap-3 h-fit">
          <Panel theme="dark">
            <PanelHead theme="dark"><PanelTitle theme="dark">Action panel</PanelTitle><PanelTag variant="ai">CFO</PanelTag></PanelHead>
            <div className="p-3 grid gap-2">
              <Button theme="dark" variant="primary">Approve submit</Button>
              <Button theme="dark" variant="secondary">Request evidence</Button>
              <Button theme="dark" variant="danger">Reject draft</Button>
            </div>
          </Panel>
          <Panel theme="dark">
            <PanelHead theme="dark"><PanelTitle theme="dark">XAI waterfall</PanelTitle></PanelHead>
            <div className="p-3 grid gap-2">
              {FEATURES.map((feature) => (
                <div key={feature.feature} className="grid grid-cols-[96px_1fr_42px] items-center gap-2 text-[10px]">
                  <span className="text-cfo-text1 truncate">{feature.feature}</span>
                  <div className="h-4 bg-cfo-bg0 rounded-sm overflow-hidden">
                    <div className="h-full bg-cfo-red-dim text-cfo-red text-right px-1" style={{ width: `${feature.weight * 100 * 2}%` }}>{feature.value}</div>
                  </div>
                  <span className="text-cfo-text2 tabular-nums">{Math.round(feature.weight * 100)}%</span>
                </div>
              ))}
            </div>
          </Panel>
          <Panel theme="dark">
            <PanelHead theme="dark"><PanelTitle theme="dark">Timeline</PanelTitle></PanelHead>
            <div className="p-3 space-y-3">
              {["Txn captured", "Risk scored", "Alert pushed", "STR generated"].map((item, index) => (
                <div key={item} className="flex gap-2 text-[10px] text-cfo-text1">
                  <span className="w-2 h-2 mt-1 rounded-full bg-cfo-teal" />
                  <span>{item}<br /><span className="text-cfo-text2">T+{index * 18} sec</span></span>
                </div>
              ))}
            </div>
          </Panel>
        </aside>
      </div>
    </>
  );
}

function ReportSection({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="mb-5">
      <h2 className="font-display text-[14px] font-bold border-b border-slate-200 pb-2 mb-2">{title}</h2>
      {children}
    </section>
  );
}

function GridRow({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[160px_1fr] text-[12px] border-b border-slate-100 py-2">
      <div className="text-slate-500">{label}</div>
      <div className="font-medium">{value}</div>
    </div>
  );
}
