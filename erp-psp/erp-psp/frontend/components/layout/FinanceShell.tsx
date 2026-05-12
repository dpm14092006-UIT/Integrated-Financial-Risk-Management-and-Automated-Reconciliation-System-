"use client";

import { GitMerge, Receipt, CreditCard, Landmark, Coins, BookOpen, Scale, BarChart3, type LucideIcon } from "lucide-react";
import { useAuthStore } from "../../store/auth";
import { SidebarItem } from "../ui/SidebarItem";

interface NavSection {
  label: string;
  items: Array<{
    href: string;
    label: string;
    icon: LucideIcon;
    badge?: { count: number; tone?: "warn" | "ok" | "danger" };
  }>;
}

const SECTIONS: NavSection[] = [
  {
    label: "Workflows",
    items: [
      { href: "/finance/reconciliation", label: "Reconciliation", icon: GitMerge, badge: { count: 7, tone: "danger" } },
      { href: "/finance/ar", label: "AR / Invoices", icon: Receipt, badge: { count: 3, tone: "warn" } },
      { href: "/finance/ap", label: "AP / Bills", icon: CreditCard },
    ],
  },
  {
    label: "Master data",
    items: [
      { href: "/finance/master-data", label: "Counterparties", icon: Landmark },
      { href: "/finance/master-data?tab=accounts", label: "Chart of accounts", icon: Coins },
      { href: "/finance/master-data?tab=journals", label: "Journal entries", icon: BookOpen },
    ],
  },
  {
    label: "Reports",
    items: [
      { href: "/finance/dashboard", label: "Trial balance", icon: Scale },
      { href: "/finance/dashboard?tab=aging", label: "Aging report", icon: BarChart3 },
    ],
  },
];

export function FinanceShell({ children }: { children: React.ReactNode }) {
  const user = useAuthStore((s) => s.user);
  const initials = (user?.email ?? "NT").slice(0, 2).toUpperCase();
  const today = new Date().toLocaleDateString("vi-VN");

  return (
    <div className="grid grid-cols-[192px_1fr] grid-rows-[48px_1fr] min-h-screen bg-fin-bg0 text-fin-text0">
      {/* Topbar spans full width */}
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
          <div key={section.label} className="px-2.5 mb-5">
            <div className="text-[9px] tracking-widest3 text-fin-text3 px-1 mb-1.5 uppercase">
              {section.label}
            </div>
            {section.items.map((item) => (
              <SidebarItem key={item.href} href={item.href} label={item.label} icon={item.icon} theme="finance" badge={item.badge?.count} />
            ))}
          </div>
        ))}
      </aside>

      {/* Main */}
      <main className="bg-fin-bg0 overflow-y-auto flex flex-col">{children}</main>
    </div>
  );
}
