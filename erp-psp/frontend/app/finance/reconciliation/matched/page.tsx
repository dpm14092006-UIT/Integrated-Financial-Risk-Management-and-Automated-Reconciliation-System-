"use client";

import { CheckCircle2 } from "lucide-react";

export default function MatchedPage() {
  return (
    <>
      <div className="ph">
        <div>
          <div className="ph-title">Đã khớp</div>
          <div className="ph-sub">Danh sách giao dịch đã khớp hoàn toàn</div>
        </div>
      </div>
      <div className="erp-body" style={{ display: "flex", alignItems: "center", justifyContent: "center", minHeight: 400 }}>
        <div style={{ textAlign: "center" }}>
          <CheckCircle2 size={48} style={{ margin: "0 auto 16px", opacity: 0.25, color: "var(--t3)" }} />
          <div style={{ fontSize: 15, fontWeight: 600, color: "var(--t1)", marginBottom: 4 }}>Đã khớp</div>
          <div style={{ fontSize: 12, color: "var(--t2)", maxWidth: 400 }}>Danh sách giao dịch đã khớp hoàn toàn</div>
        </div>
      </div>
    </>
  );
}
