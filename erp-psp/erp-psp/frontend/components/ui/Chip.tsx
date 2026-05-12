"use client";

import { cn } from "../../lib/cn";

export type ChipVariant =
  | "matched"
  | "partial"
  | "unmatched"
  | "draft"
  | "sent"
  | "overdue"
  | "paid"
  | "pending"
  | "approved";

const lightMap: Record<ChipVariant, string> = {
  matched: "bg-fin-green-bg text-fin-green-dk",
  paid: "bg-fin-green-bg text-fin-green-dk",
  approved: "bg-fin-green-bg text-fin-green-dk",
  partial: "bg-fin-amber-bg text-fin-amber",
  pending: "bg-fin-amber-bg text-fin-amber",
  unmatched: "bg-fin-red-bg text-fin-red-dk",
  overdue: "bg-fin-red-bg text-fin-red-dk",
  draft: "bg-fin-bg2 text-fin-text2 border border-fin-border",
  sent: "bg-fin-blue-bg text-fin-blue-dk",
};

const darkMap: Record<ChipVariant, string> = {
  matched: "bg-cfo-green-dim text-cfo-green",
  paid: "bg-cfo-green-dim text-cfo-green",
  approved: "bg-cfo-green-dim text-cfo-green",
  partial: "bg-cfo-amber-dim text-cfo-amber",
  pending: "bg-cfo-amber-dim text-cfo-amber",
  unmatched: "bg-cfo-red-dim text-cfo-red",
  overdue: "bg-cfo-red-dim text-cfo-red",
  draft: "bg-cfo-bg2 text-cfo-text2",
  sent: "bg-cfo-blue-dim text-cfo-blue",
};

interface ChipProps {
  variant: ChipVariant;
  theme?: "light" | "dark";
  children: React.ReactNode;
  className?: string;
}

export function Chip({ variant, theme = "light", children, className }: ChipProps) {
  const map = theme === "dark" ? darkMap : lightMap;
  return <span className={cn("chip", map[variant], className)}>{children}</span>;
}
