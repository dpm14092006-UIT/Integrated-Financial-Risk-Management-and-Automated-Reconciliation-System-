"use client";

import { memo, useEffect, useMemo, useState } from "react";
import {
  Activity,
  Bell,
  Brain,
  Briefcase,
  FileWarning,
  GitMerge,
  History,
  Layers,
  LayoutDashboard,
  ScanSearch,
  ScrollText,
  Settings,
  ShieldAlert,
  Users,
  Wallet,
  type LucideIcon,
} from "lucide-react";

import { useLanguage } from "../../lib/i18n";
import { useAuthStore } from "../../store/auth";
import { useNotificationStore } from "../../store/notifications";
import { SseIndicator } from "../ui/SseIndicator";
import { SidebarItem } from "../ui/SidebarItem";
import { LanguageToggle } from "./LanguageToggle";

type NavSection = {
  label: string;
  items: Array<{ href: string; label: string; icon: LucideIcon; badge?: number }>;
};

export function CfoShell({ children }: { children: React.ReactNode }) {
  const user = useAuthStore((s) => s.user);
  const { t } = useLanguage();
  const initials = (user?.email ?? "CF").slice(0, 2).toUpperCase();
  const unread = useNotificationStore((s) => s.unread);

  const nav = useMemo<NavSection[]>(
    () => [
      { label: t("overview"), items: [{ href: "/executive/overview", label: t("dashboard"), icon: LayoutDashboard }] },
      {
        label: t("amlCompliance"),
        items: [
          { href: "/executive/pre-screening", label: t("preScreening"), icon: ScanSearch },
          { href: "/executive/risk", label: t("riskScoring"), icon: ShieldAlert, badge: 3 },
          { href: "/executive/case-management", label: t("caseManagement"), icon: Briefcase },
          { href: "/executive/str-reports", label: t("sarCtrReports"), icon: FileWarning },
        ],
      },
      {
        label: t("operations"),
        items: [
          { href: "/executive/transaction-monitor", label: t("transactionMonitor"), icon: Activity },
          { href: "/executive/reviewed-transactions", label: t("reviewArchive"), icon: History },
          { href: "/executive/reconciliation", label: t("reconciliation"), icon: GitMerge, badge: 7 },
          { href: "/executive/settlement", label: t("settlement"), icon: Wallet },
        ],
      },
      {
        label: t("administration"),
        items: [
          { href: "/executive/user-management", label: t("userManagement"), icon: Users },
          { href: "/executive/audit-log", label: t("auditLog"), icon: ScrollText },
          { href: "/executive/system-config", label: t("systemConfig"), icon: Settings },
        ],
      },
      {
        label: t("modelManagement"),
        items: [
          { href: "/executive/ml-models", label: t("mlModels"), icon: Brain },
          { href: "/executive/training-history", label: t("trainingHistory"), icon: History },
          { href: "/executive/feature-explorer", label: t("featureExplorer"), icon: Layers },
        ],
      },
    ],
    [t],
  );

  return (
    <div className="grid grid-cols-[220px_1fr] grid-rows-[48px_1fr] min-h-screen bg-cfo-bg0 text-cfo-text0">
      <header className="col-span-2 bg-cfo-bg1 border-b border-cfo-border flex items-center px-4 gap-4 z-10">
        <div className="flex items-center gap-2 font-display text-[15px] font-bold text-cfo-text0 tracking-wide">
          <span className="w-2 h-2 rounded-full bg-cfo-blue shadow-[0_0_0_2px_#0d4a8a]" />
          SENTINEL ERP
        </div>
        <span className="w-px h-5 bg-cfo-border" />
        <span className="text-[10px] text-cfo-teal border border-cfo-teal-dim px-2 py-[2px] rounded-sm tracking-widest2">
          PSP LIVE
        </span>
        <span className="w-px h-5 bg-cfo-border" />
        <SseIndicator />
        <div className="ml-auto flex items-center gap-3">
          <LanguageToggle theme="cfo" />
          <HeaderClock />
          <button className="relative cursor-pointer">
            <Bell size={16} className="text-cfo-text1" />
            {unread > 0 && <span className="absolute -top-0.5 -right-0.5 w-[7px] h-[7px] bg-cfo-red rounded-full border border-cfo-bg1" />}
          </button>
          <span className="w-px h-5 bg-cfo-border" />
          <div className="w-7 h-7 bg-cfo-blue-dim border border-cfo-blue rounded-full flex items-center justify-center text-[11px] text-cfo-blue cursor-pointer">
            {initials}
          </div>
        </div>
      </header>

      <aside className="bg-cfo-bg1 border-r border-cfo-border py-3 overflow-y-auto">
        {nav.map((section) => (
          <div key={section.label} className="px-3 mb-4">
            <div className="text-[9px] tracking-widest3 text-cfo-text2 uppercase px-1 mb-1.5">{section.label}</div>
            {section.items.map(({ href, label, icon, badge }) => (
              <SidebarItem key={href} href={href} label={label} icon={icon} badge={badge} theme="cfo" />
            ))}
          </div>
        ))}
        <div className="px-3 mt-auto">
          <div className="text-[9px] tracking-widest3 text-cfo-text2 uppercase px-1 mb-1">{t("system")}</div>
          <SystemRow label="DuckDB" />
          <SystemRow label="AI Engine" />
          <SystemRow label="Celery" />
          <SystemRow label="Recon lag 2m" warn />
        </div>
      </aside>

      <main className="bg-cfo-bg0 overflow-y-auto flex flex-col">{children}</main>
    </div>
  );
}

const HeaderClock = memo(function HeaderClock() {
  const [clock, setClock] = useState("--:--:-- ICT");

  useEffect(() => {
    const tick = () => {
      const d = new Date();
      const pad = (n: number) => String(n).padStart(2, "0");
      setClock(`${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())} ICT`);
    };
    tick();
    const id = window.setInterval(tick, 1000);
    return () => window.clearInterval(id);
  }, []);

  return <span className="text-[11px] text-cfo-text2 tabular-nums">{clock}</span>;
});

const SystemRow = memo(function SystemRow({ label, warn = false }: { label: string; warn?: boolean }) {
  return (
    <div className="flex items-center gap-1.5 text-[10px] text-cfo-text2 mb-1">
      <span className={`${warn ? "bg-cfo-amber" : "bg-cfo-green"} w-1.5 h-1.5 rounded-full`} />
      {label}
    </div>
  );
});
