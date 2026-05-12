"use client";

import { Chip, type ChipVariant } from "../ui/Chip";

interface StatusBadgeProps {
  status: string;
  type: "invoice" | "bill" | "reconciliation" | "risk";
  theme?: "light" | "dark";
}

const variantMap: Record<string, ChipVariant> = {
  PAID: "paid",
  MATCHED: "matched",
  LOW: "matched",
  APPROVED: "approved",
  SENT: "sent",
  PENDING: "pending",
  MEDIUM: "pending",
  PARTIAL: "partial",
  PENDING_MANUAL: "partial",
  OVERDUE: "overdue",
  UNMATCHED: "unmatched",
  CRITICAL: "unmatched",
  HIGH: "unmatched",
  DRAFT: "draft",
};

export default function StatusBadge({ status, theme = "light" }: StatusBadgeProps) {
  const normalized = String(status ?? "DRAFT").toUpperCase();
  return <Chip variant={variantMap[normalized] ?? "draft"} theme={theme}>{normalized}</Chip>;
}
