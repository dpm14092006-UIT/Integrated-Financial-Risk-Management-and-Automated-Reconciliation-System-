"use client";

import { ArrowLeftRight } from "lucide-react";

export default function FxPage() {
  return (
    <>
      <div className="ph">
        <div>
          <div className="ph-title">Tỉ giá · FX</div>
          <div className="ph-sub">Quản lý tỉ giá ngoại tệ — cập nhật, lịch sử, chênh lệch</div>
        </div>
      </div>
      <div className="erp-body" style={{ display: "flex", alignItems: "center", justifyContent: "center", minHeight: 400 }}>
        <div style={{ textAlign: "center" }}>
          <ArrowLeftRight size={48} style={{ margin: "0 auto 16px", opacity: 0.25, color: "var(--t3)" }} />
          <div style={{ fontSize: 15, fontWeight: 600, color: "var(--t1)", marginBottom: 4 }}>Tỉ giá · FX</div>
          <div style={{ fontSize: 12, color: "var(--t2)", maxWidth: 400 }}>Quản lý tỉ giá ngoại tệ — cập nhật, lịch sử, chênh lệch</div>
        </div>
      </div>
    </>
  );
}
