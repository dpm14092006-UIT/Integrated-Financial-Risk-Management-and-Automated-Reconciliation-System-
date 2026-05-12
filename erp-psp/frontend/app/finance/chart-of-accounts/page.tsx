"use client";

import { ListTree } from "lucide-react";

export default function ChartOfAccountsPage() {
  return (
    <>
      <div className="ph">
        <div>
          <div className="ph-title">Cây tài khoản</div>
          <div className="ph-sub">Hệ thống tài khoản kế toán — phân cấp, mã số, loại tài khoản</div>
        </div>
      </div>
      <div className="erp-body" style={{ display: "flex", alignItems: "center", justifyContent: "center", minHeight: 400 }}>
        <div style={{ textAlign: "center" }}>
          <ListTree size={48} style={{ margin: "0 auto 16px", opacity: 0.25, color: "var(--t3)" }} />
          <div style={{ fontSize: 15, fontWeight: 600, color: "var(--t1)", marginBottom: 4 }}>Cây tài khoản</div>
          <div style={{ fontSize: 12, color: "var(--t2)", maxWidth: 400 }}>Hệ thống tài khoản kế toán — phân cấp, mã số, loại tài khoản</div>
        </div>
      </div>
    </>
  );
}
