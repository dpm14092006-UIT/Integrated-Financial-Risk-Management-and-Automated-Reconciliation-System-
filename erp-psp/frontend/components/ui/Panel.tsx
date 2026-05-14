"use client";

import { memo } from "react";
import { cn } from "../../lib/cn";

interface PanelProps {
  theme?: "light" | "dark";
  className?: string;
  children: React.ReactNode;
}

export const Panel = memo(function Panel({ theme = "light", className, children }: PanelProps) {
  const base =
    theme === "dark"
      ? "panel-finance bg-cfo-bg1 border border-cfo-border rounded"
      : "bg-fin-bg1 border border-fin-border rounded";
  return <div className={cn(base, "overflow-hidden", className)}>{children}</div>;
});

interface PanelHeadProps {
  theme?: "light" | "dark";
  children: React.ReactNode;
  className?: string;
}

export function PanelHead({ theme = "light", children, className }: PanelHeadProps) {
  const border = theme === "dark" ? "border-cfo-border" : "border-fin-border";
  return (
    <div className={cn("px-3.5 py-2.5 border-b flex items-center gap-2", border, className)}>
      {children}
    </div>
  );
}

interface PanelTitleProps {
  theme?: "light" | "dark";
  children: React.ReactNode;
  className?: string;
}

export function PanelTitle({ theme = "light", children, className }: PanelTitleProps) {
  const color = theme === "dark" ? "text-cfo-text0" : "text-fin-text0";
  return <span className={cn("text-[11px] font-medium", color, className)}>{children}</span>;
}

interface PanelTagProps {
  variant: "live" | "ai";
  children: React.ReactNode;
}

export function PanelTag({ variant, children }: PanelTagProps) {
  const cls =
    variant === "live"
      ? "bg-cfo-teal-dim text-cfo-teal"
      : "bg-cfo-blue-dim text-cfo-blue";
  return (
    <span className={cn("text-[9px] px-1.5 py-0.5 rounded-sm tracking-wide", cls)}>
      {children}
    </span>
  );
}
