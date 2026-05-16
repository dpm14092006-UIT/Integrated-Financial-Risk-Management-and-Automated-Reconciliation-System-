"use client";

import {
  ArrowDownToLine,
  ArrowLeftRight,
  ArrowUpFromLine,
  Banknote,
  BookOpen,
  Building2,
  CalendarDays,
  CheckCircle2,
  ClipboardList,
  Combine,
  LayoutDashboard,
  ListTree,
  ShieldAlert,
  SplitSquareHorizontal,
  Upload,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useLanguage } from "../../lib/i18n";
import { useAuthStore } from "../../store/auth";
import { SidebarItem } from "../ui/SidebarItem";
import { LanguageToggle } from "./LanguageToggle";

interface NavSection {
  label: string;
  items: Array<{
    href: string;
    label: string;
    icon: LucideIcon;
    badge?: number;
  }>;
}

export function FinanceShell({ children }: { children: React.ReactNode }) {
  const user = useAuthStore((s) => s.user);
  const { t, formatDate } = useLanguage();
  const initials = (user?.email ?? "NT").slice(0, 2).toUpperCase();
  const [today, setToday] = useState("");

  useEffect(() => {
    setToday(formatDate(new Date()));
  }, [formatDate]);

  const sections = useMemo<NavSection[]>(
    () => [
      {
        label: t("financeRecon"),
        items: [
          { href: "/finance/reconciliation/dashboard", label: t("overview"), icon: LayoutDashboard },
          { href: "/finance/reconciliation", label: t("worklist"), icon: ClipboardList, badge: 662 },
          { href: "/finance/reconciliation/partial", label: t("partialMatch"), icon: SplitSquareHorizontal, badge: 23 },
          { href: "/finance/reconciliation/matched", label: t("matched"), icon: CheckCircle2, badge: 847 },
          { href: "/finance/reconciliation/manual-match", label: t("manualMatch"), icon: Combine },
        ],
      },
      {
        label: t("generalLedger"),
        items: [
          { href: "/finance/journals", label: t("journalEntries"), icon: BookOpen },
          { href: "/finance/chart-of-accounts", label: t("chartOfAccounts"), icon: ListTree },
          { href: "/finance/fixed-assets", label: t("fixedAssets"), icon: Building2 },
          { href: "/finance/fiscal-periods", label: t("fiscalPeriods"), icon: CalendarDays },
        ],
      },
      {
        label: t("arApTreasury"),
        items: [
          { href: "/finance/ar", label: t("accountsReceivable"), icon: ArrowUpFromLine, badge: 42 },
          { href: "/finance/ap", label: t("accountsPayable"), icon: ArrowDownToLine, badge: 18 },
          { href: "/finance/cash", label: t("cash"), icon: Banknote },
          { href: "/finance/fx", label: t("fx"), icon: ArrowLeftRight },
        ],
      },
      {
        label: t("input"),
        items: [
          { href: "/finance/reconciliation/import", label: t("importStatement"), icon: Upload },
          { href: "/finance/transactions/import", label: t("importTransactions"), icon: Upload },
        ],
      },
      {
        label: t("riskControls"),
        items: [{ href: "/finance/risk-review", label: t("mediumReview"), icon: ShieldAlert }],
      },
    ],
    [t],
  );

  return (
    <div className="grid grid-cols-[220px_1fr] grid-rows-[48px_1fr] min-h-screen bg-fin-bg0 text-fin-text0">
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
        <span className="text-[10px] text-fin-text2">{t("financeRole")}</span>
        <div className="ml-auto flex items-center gap-2.5">
          <LanguageToggle theme="finance" />
          <span className="text-[10px] text-fin-text2">
            {today} · VCB batch: <span className="text-fin-green-md">{t("imported")}</span>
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

      <aside className="bg-fin-bg1 border-r border-fin-border py-3 overflow-y-auto">
        {sections.map((section) => (
          <div key={section.label} className="px-2.5 mb-4">
            <div className="text-[9px] tracking-widest3 text-fin-text3 px-1 mb-1.5 uppercase">
              {section.label}
            </div>
            {section.items.map((item) => (
              <SidebarItem key={item.href} href={item.href} label={item.label} icon={item.icon} theme="finance" badge={item.badge} />
            ))}
          </div>
        ))}
      </aside>

      <main className="bg-fin-bg0 overflow-y-auto flex flex-col">{children}</main>
    </div>
  );
}
