"use client";

import { BookOpen } from "lucide-react";

export default function JournalsPage() {
  return (
    <>
      <div className="ph">
        <div>
          <div className="ph-title">Bút toán</div>
          <div className="ph-sub">Quản lý bút toán kế toán — nhập liệu, duyệt, đăng sổ</div>
        </div>
      </div>
      <div className="erp-body" style={{ display: "flex", alignItems: "center", justifyContent: "center", minHeight: 400 }}>
        <div style={{ textAlign: "center" }}>
          <BookOpen size={48} style={{ margin: "0 auto 16px", opacity: 0.25, color: "var(--t3)" }} />
          <div style={{ fontSize: 15, fontWeight: 600, color: "var(--t1)", marginBottom: 4 }}>Bút toán</div>
          <div style={{ fontSize: 12, color: "var(--t2)", maxWidth: 400 }}>Quản lý bút toán kế toán — nhập liệu, duyệt, đăng sổ</div>
        </div>
      </div>
    </>
  );
}
