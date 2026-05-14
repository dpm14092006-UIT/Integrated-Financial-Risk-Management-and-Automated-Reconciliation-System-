"use client";

import { Banknote } from "lucide-react";

export default function CashPage() {
  return (
    <>
      <div className="ph">
        <div>
          <div className="ph-title">Ngân quỹ · Cash</div>
          <div className="ph-sub">Quản lý tiền mặt — thu chi, số dư, dự báo dòng tiền</div>
        </div>
      </div>
      <div className="erp-body" style={{ display: "flex", alignItems: "center", justifyContent: "center", minHeight: 400 }}>
        <div style={{ textAlign: "center" }}>
          <Banknote size={48} style={{ margin: "0 auto 16px", opacity: 0.25, color: "var(--t3)" }} />
          <div style={{ fontSize: 15, fontWeight: 600, color: "var(--t1)", marginBottom: 4 }}>Ngân quỹ · Cash</div>
          <div style={{ fontSize: 12, color: "var(--t2)", maxWidth: 400 }}>Quản lý tiền mặt — thu chi, số dư, dự báo dòng tiền</div>
        </div>
      </div>
    </>
  );
}
