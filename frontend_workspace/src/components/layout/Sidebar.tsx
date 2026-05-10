'use client';

import Link from "next/link";
import { useState } from "react";
import { PostJournalModal } from "@/components/finance/PostJournalModal";

const navItems = [
  { label: "Home", href: "/" },
  { label: "Invoicing", href: "/invoicing" },
  { label: "Master Data", href: "/master-data" },
  { label: "  ↳ Trial Balance", href: "/finance/master-data/trial-balance" },
  { label: "  ↳ Account Statement", href: "/finance/master-data/account-statement" },
  { label: "Payment Register", href: "/payment-register" },
  { label: "Liquidity Flow", href: "/liquidity-flow" },
  { label: "Risk Sentinel", href: "/risk-sentinel" },
  { label: "Reconciliation", href: "/reconciliation" }
];

export default function Sidebar() {
  const [postJournalOpen, setPostJournalOpen] = useState(false);

  return (
    <>
      <aside className="sidebar">
        <h2>Risk Operations</h2>
        <nav>
          {navItems.map((item) => (
            <Link key={item.href} href={item.href}>
              {item.label}
            </Link>
          ))}
          <button
            onClick={() => setPostJournalOpen(true)}
            className="block w-full text-left px-4 py-2 text-sm text-blue-600 hover:text-blue-700 font-medium mt-2"
          >
            + Bút toán thủ công
          </button>
        </nav>
      </aside>

      <PostJournalModal
        open={postJournalOpen}
        onOpenChange={setPostJournalOpen}
      />
    </>
  );
}
