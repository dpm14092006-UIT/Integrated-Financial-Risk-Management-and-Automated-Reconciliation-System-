"use client";

import { SplitSquareHorizontal } from "lucide-react";

export default function PartialMatchPage() {
  return (
    <>
      <div className="ph">
        <div>
          <div className="ph-title">Khớp một phần</div>
          <div className="ph-sub">Danh sách giao dịch khớp một phần — cần xử lý thủ công</div>
        </div>
      </div>
      <div className="erp-body" style={{ display: "flex", alignItems: "center", justifyContent: "center", minHeight: 400 }}>
        <div style={{ textAlign: "center" }}>
          <SplitSquareHorizontal size={48} style={{ margin: "0 auto 16px", opacity: 0.25, color: "var(--t3)" }} />
          <div style={{ fontSize: 15, fontWeight: 600, color: "var(--t1)", marginBottom: 4 }}>Khớp một phần</div>
          <div style={{ fontSize: 12, color: "var(--t2)", maxWidth: 400 }}>Danh sách giao dịch khớp một phần — cần xử lý thủ công</div>
        </div>
      </div>
    </>
  );
}
