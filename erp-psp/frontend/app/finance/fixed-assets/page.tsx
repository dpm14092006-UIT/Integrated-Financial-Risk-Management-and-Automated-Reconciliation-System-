"use client";

import { Building2 } from "lucide-react";

export default function FixedAssetsPage() {
  return (
    <>
      <div className="ph">
        <div>
          <div className="ph-title">Tài sản cố định</div>
          <div className="ph-sub">Quản lý tài sản cố định — khấu hao, thanh lý, kiểm kê</div>
        </div>
      </div>
      <div className="erp-body" style={{ display: "flex", alignItems: "center", justifyContent: "center", minHeight: 400 }}>
        <div style={{ textAlign: "center" }}>
          <Building2 size={48} style={{ margin: "0 auto 16px", opacity: 0.25, color: "var(--t3)" }} />
          <div style={{ fontSize: 15, fontWeight: 600, color: "var(--t1)", marginBottom: 4 }}>Tài sản cố định</div>
          <div style={{ fontSize: 12, color: "var(--t2)", maxWidth: 400 }}>Quản lý tài sản cố định — khấu hao, thanh lý, kiểm kê</div>
        </div>
      </div>
    </>
  );
}
