"use client";

import NotificationBell from "./NotificationBell";
import { SseIndicator } from "../ui/SseIndicator";
import { cn } from "../../lib/cn";

interface TopBarProps {
  title: string;
  subtitle?: string;
  userEmail?: string;
  variant?: "finance" | "cfo";
}

export default function TopBar({ title, subtitle, userEmail, variant = "finance" }: TopBarProps) {
  const dark = variant === "cfo";
  return (
    <header
      className={cn(
        "h-12 flex items-center px-4 gap-3 border-b",
        dark ? "bg-cfo-bg1 border-cfo-border text-cfo-text0" : "bg-fin-bg1 border-fin-border text-fin-text0"
      )}
    >
      <div>
        <h1 className="font-display text-[14px] font-medium leading-none">{title}</h1>
        {subtitle && <p className={cn("text-[10px] mt-1", dark ? "text-cfo-text2" : "text-fin-text2")}>{subtitle}</p>}
      </div>
      <div className="ml-auto flex items-center gap-3">
        {dark && <SseIndicator />}
        {userEmail && <span className={cn("text-[10px] truncate max-w-[180px]", dark ? "text-cfo-text1" : "text-fin-text2")}>{userEmail}</span>}
        <NotificationBell />
      </div>
    </header>
  );
}
