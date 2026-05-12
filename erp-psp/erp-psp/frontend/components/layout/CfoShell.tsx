"use client";

import {
  LayoutDashboard,
  TrendingUp,
  ShieldCheck,
  FileWarning,
  GitMerge,
  Receipt,
  CreditCard,
  Database,
  Bell,
  type LucideIcon,
} from "lucide-react";

import { SseIndicator } from "../ui/SseIndicator";
import { SidebarItem } from "../ui/SidebarItem";
import { useAuthStore } from "../../store/auth";
import { useNotificationStore } from "../../store/notifications";
import { memo, useEffect, useState } from "react";

const NAV_EXEC = [
  { href: "/executive/overview", label: "Overview", icon: LayoutDashboard },
  { href: "/executive/liquidity", label: "Liquidity", icon: TrendingUp },
  { href: "/executive/risk", label: "Risk map", icon: ShieldCheck, badge: 3 },
  { href: "/executive/str-reports", label: "STR reports", icon: FileWarning },
];
const NAV_FIN = [
  { href: "/finance/reconciliation", label: "Reconciliation", icon: GitMerge, badge: 7 },
  { href: "/finance/ar", label: "AR / Invoices", icon: Receipt },
  { href: "/finance/ap", label: "AP / Bills", icon: CreditCard },
  { href: "/finance/master-data", label: "Master data", icon: Database },
];

export function CfoShell({ children }: { children: React.ReactNode }) {
  const user = useAuthStore((s) => s.user);
  const initials = (user?.email ?? "CF").slice(0, 2).toUpperCase();
  const unread = useNotificationStore((s) => s.unread);

  return (
    <div className="grid grid-cols-[200px_1fr] grid-rows-[48px_1fr] min-h-screen bg-cfo-bg0 text-cfo-text0">
      {/* topbar */}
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
          <Clock />
          <button className="relative cursor-pointer">
            <Bell size={16} className="text-cfo-text1" />
            {unread > 0 && (
              <span className="absolute -top-0.5 -right-0.5 w-[7px] h-[7px] bg-cfo-red rounded-full border border-cfo-bg1" />
            )}
          </button>
          <span className="w-px h-5 bg-cfo-border" />
          <div className="w-7 h-7 bg-cfo-blue-dim border border-cfo-blue rounded-full flex items-center justify-center text-[11px] text-cfo-blue cursor-pointer">
            {initials}
          </div>
        </div>
      </header>

      {/* sidebar */}
      <aside className="bg-cfo-bg1 border-r border-cfo-border py-3 overflow-y-auto">
        <SidebarSection label="Executive" items={NAV_EXEC} />
        <SidebarSection label="Finance" items={NAV_FIN} />
        <div className="px-3 mt-auto">
          <div className="text-[9px] tracking-widest3 text-cfo-text2 uppercase px-1 mb-1">System</div>
          <SystemRow label="DuckDB" />
          <SystemRow label="BentoML" />
          <SystemRow label="Celery" />
          <SystemRow label="Recon lag 2m" warn />
        </div>
      </aside>

      <main className="bg-cfo-bg0 overflow-y-auto flex flex-col">{children}</main>
    </div>
  );
}

const Clock = memo(function Clock() {
  const [clock, setClock] = useState("--:-- ICT");

  useEffect(() => {
    const tick = () => {
      const d = new Date();
      const pad = (n: number) => String(n).padStart(2, "0");
      setClock(`${pad(d.getHours())}:${pad(d.getMinutes())} ICT`);
    };
    tick();
    const id = setInterval(tick, 30_000);
    return () => clearInterval(id);
  }, []);

  return <span className="text-[11px] text-cfo-text2 tabular-nums">{clock}</span>;
});

function SidebarSection({
  label,
  items,
}: {
  label: string;
  items: Array<{ href: string; label: string; icon: LucideIcon; badge?: number }>;
}) {
  return (
    <div className="px-3 mb-5">
      <div className="text-[9px] tracking-widest3 text-cfo-text2 uppercase px-1 mb-1.5">{label}</div>
      {items.map(({ href, label: lbl, icon, badge }) => (
        <SidebarItem key={href} href={href} label={lbl} icon={icon} badge={badge} theme="cfo" />
      ))}
    </div>
  );
}

function SystemRow({ label, warn = false }: { label: string; warn?: boolean }) {
  return (
    <div className="flex items-center gap-1.5 text-[10px] text-cfo-text2 mb-1">
      <span className={`${warn ? "bg-cfo-amber" : "bg-cfo-green"} w-1.5 h-1.5 rounded-full`} />
      {label}
    </div>
  );
}
