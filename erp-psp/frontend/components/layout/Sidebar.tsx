"use client";

import * as Icons from "lucide-react";
import type { LucideIcon } from "lucide-react";

import { SidebarItem } from "../ui/SidebarItem";

export interface NavItem {
  href: string;
  label: string;
  icon: string;
  badge?: number | string;
}

interface SidebarProps {
  items: NavItem[];
  accentColor: string;
  theme?: "finance" | "cfo";
  title?: string;
}

export default function Sidebar({ items, theme = "finance", title = "SENTINEL ERP" }: SidebarProps) {
  const dark = theme === "cfo";
  return (
    <aside className={dark ? "bg-cfo-bg1 border-r border-cfo-border py-3" : "bg-fin-bg1 border-r border-fin-border py-3"}>
      <div className={dark ? "px-4 pb-3 font-display text-[14px] font-bold text-cfo-text0" : "px-4 pb-3 font-display text-[14px] font-bold text-fin-text0"}>
        {title}
      </div>
      <nav className="px-2">
        {items.map((item) => {
          const Icon = (Icons as unknown as Record<string, LucideIcon>)[item.icon];
          if (!Icon) return null;
          return <SidebarItem key={item.href} href={item.href} label={item.label} icon={Icon} badge={item.badge} theme={theme} />;
        })}
      </nav>
    </aside>
  );
}
