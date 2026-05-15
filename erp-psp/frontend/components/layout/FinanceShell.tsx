"use client";

import {
  LayoutDashboard,
  ClipboardList,
  SplitSquareHorizontal,
  CheckCircle2,
  Combine,
  BookOpen,
  ListTree,
  Building2,
  CalendarDays,
  ArrowUpFromLine,
  ArrowDownToLine,
  Banknote,
  ArrowLeftRight,
  Upload,
  ShieldAlert,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useState } from "react";
import { useAuthStore } from "../../store/auth";
import { SidebarItem } from "../ui/SidebarItem";

interface NavSection {
  label: string;
  items: Array<{
    href: string;
    label: string;
    icon: LucideIcon;
    badge?: number;
  }>;
}

const SECTIONS: NavSection[] = [
  {
    label: "Tài chính · Đối soát",
    items: [
      { href: "/finance/reconciliation/dashboard", label: "Tổng quan", icon: LayoutDashboard },
      { href: "/finance/reconciliation", label: "Worklist", icon: ClipboardList, badge: 662 },
      { href: "/finance/reconciliation/partial", label: "Khớp một phần", icon: SplitSquareHorizontal, badge: 23 },
      { href: "/finance/reconciliation/matched", label: "Đã khớp", icon: CheckCircle2, badge: 847 },
      { href: "/finance/reconciliation/manual-match", label: "Khớp thủ công", icon: Combine },
    ],
  },
  {
    label: "Sổ cái · GL",
    items: [
      { href: "/finance/journals", label: "Bút toán", icon: BookOpen },
      { href: "/finance/chart-of-accounts", label: "Cây tài khoản", icon: ListTree },
      { href: "/finance/fixed-assets", label: "Tài sản cố định", icon: Building2 },
      { href: "/finance/fiscal-periods", label: "Kỳ kế toán", icon: CalendarDays },
    ],
  },
  {
    label: "AR · AP · Ngân quỹ",
    items: [
      { href: "/finance/ar", label: "Phải thu (AR)", icon: ArrowUpFromLine, badge: 42 },
      { href: "/finance/ap", label: "Phải trả (AP)", icon: ArrowDownToLine, badge: 18 },
      { href: "/finance/cash", label: "Ngân quỹ · Cash", icon: Banknote },
      { href: "/finance/fx", label: "Tỉ giá · FX", icon: ArrowLeftRight },
    ],
  },
  {
    label: "Nhập · Đầu vào",
    items: [
      { href: "/finance/reconciliation/import", label: "Import sao kê", icon: Upload },
      { href: "/finance/transactions/import", label: "Import giao d?ch", icon: Upload },
    ],
  },
  {
    label: "Kiểm soát rủi ro",
    items: [
      { href: "/finance/risk-review", label: "Xét duyệt MEDIUM", icon: ShieldAlert },
    ],
  },
];

export function FinanceShell({ children }: { children: React.ReactNode }) {
  const user = useAuthStore((s) => s.user);
  const initials = (user?.email ?? "NT").slice(0, 2).toUpperCase();
  const [today, setToday] = useState("");
  useEffect(() => { setToday(new Date().toLocaleDateString("vi-VN")); }, []);

  return (
    <div className="grid grid-cols-[220px_1fr] grid-rows-[48px_1fr] min-h-screen bg-fin-bg0 text-fin-text0">
      {/* Topbar */}
      <header className="col-span-2 bg-fin-bg1 border-b border-fin-border flex items-center px-4 gap-3">
        <div className="flex items-center gap-2 font-display text-[14px] font-bold text-fin-text0">
          <span className="w-2 h-2 rounded-full bg-fin-green-md" />
          SENTINEL ERP
        </div>
        <span className="w-px h-5 bg-fin-border mx-1" />
        <span className="text-[10px] text-fin-green-md border border-fin-green-md px-2 py-[2px] rounded-sm tracking-widest2">
          FINANCE
        </span>
        <span className="w-px h-5 bg-fin-border mx-1" />
        <span className="text-[10px] text-fin-text2">Kế toán viên</span>
        <div className="ml-auto flex items-center gap-2.5">
          <span className="text-[10px] text-fin-text2">
            {today} · VCB batch: <span className="text-fin-green-md">imported</span>
          </span>
          <span className="w-px h-5 bg-fin-border mx-1" />
          <div className="flex items-center gap-2 text-[11px] text-fin-text2">
            <div className="w-[26px] h-[26px] bg-fin-green-bg border border-fin-green-md rounded-full flex items-center justify-center text-[10px] text-fin-green-dk font-medium">
              {initials}
            </div>
            <span className="truncate max-w-[160px]">{user?.email ?? "finance@psp.vn"}</span>
          </div>
        </div>
      </header>

      {/* Sidebar */}
      <aside className="bg-fin-bg1 border-r border-fin-border py-3 overflow-y-auto">
        {SECTIONS.map((section) => (
          <div key={section.label} className="px-2.5 mb-4">
            <div className="text-[9px] tracking-widest3 text-fin-text3 px-1 mb-1.5 uppercase">
              {section.label}
            </div>
            {section.items.map((item) => (
              <SidebarItem
                key={item.href}
                href={item.href}
                label={item.label}
                icon={item.icon}
                theme="finance"
                badge={item.badge}
              />
            ))}
          </div>
        ))}
      </aside>

      {/* Main */}
      <main className="bg-fin-bg0 overflow-y-auto flex flex-col">{children}</main>
    </div>
  );
}
