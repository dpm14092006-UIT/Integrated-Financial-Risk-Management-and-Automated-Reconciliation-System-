"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { LucideIcon } from "lucide-react";

import { cn } from "../../lib/cn";

interface SidebarItemProps {
  href: string;
  label: string;
  icon: LucideIcon;
  theme?: "finance" | "cfo";
  badge?: number | string;
}

export function SidebarItem({ href, label, icon: Icon, theme = "finance", badge }: SidebarItemProps) {
  const pathname = usePathname();
  const cleanHref = href.split("?")[0];
  const active = pathname === cleanHref;
  const dark = theme === "cfo";

  return (
    <Link
      href={href}
      className={cn(
        "flex items-center gap-2 px-2 py-1.5 rounded text-[11px] border transition-all mb-0.5",
        dark
          ? active
            ? "bg-cfo-blue-dim text-cfo-blue border-cfo-blue-dim"
            : "text-cfo-text1 border-transparent hover:bg-cfo-bg2 hover:text-cfo-text0"
          : active
            ? "bg-fin-green-bg text-fin-green-dk border-[rgba(26,122,80,0.2)]"
            : "text-fin-text2 border-transparent hover:bg-fin-bg2 hover:text-fin-text1"
      )}
    >
      <Icon size={13} />
      <span className="flex-1 min-w-0 leading-snug">{label}</span>
      {badge != null && (
        <span
          className={cn(
            "text-[9px] px-1.5 py-[1px] rounded-sm tabular-nums",
            dark ? "bg-cfo-red-dim text-cfo-red" : "bg-fin-red-bg text-fin-red-dk"
          )}
        >
          {badge}
        </span>
      )}
    </Link>
  );
}
