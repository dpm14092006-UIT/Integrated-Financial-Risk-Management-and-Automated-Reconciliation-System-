import Link from "next/link";

const navItems = [
  { label: "Home", href: "/" },
  { label: "Invoicing", href: "/invoicing" },
  { label: "Master Data", href: "/master-data" },
  { label: "Payment Register", href: "/payment-register" },
  { label: "Liquidity Flow", href: "/liquidity-flow" },
  { label: "Risk Sentinel", href: "/risk-sentinel" },
  { label: "Reconciliation", href: "/reconciliation" }
];

export default function Sidebar() {
  return (
    <aside className="sidebar">
      <h2>Risk Operations</h2>
      <nav>
        {navItems.map((item) => (
          <Link key={item.href} href={item.href}>
            {item.label}
          </Link>
        ))}
      </nav>
    </aside>
  );
}
