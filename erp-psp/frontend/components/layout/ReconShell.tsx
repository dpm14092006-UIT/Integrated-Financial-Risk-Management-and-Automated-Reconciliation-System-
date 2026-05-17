"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";

import { useAuthStore } from "../../store/auth";
import { useLanguage, type Locale } from "../../lib/i18n";
import { useReconciliationSummary } from "../../hooks/useReconciliation";
import { LanguageToggle } from "./LanguageToggle";

const NAV = [
  {
    grp: "Tài chính · Đối soát",
    items: [
      { k: "dashboard", ic: "◐", label: "Tổng quan", href: "/finance/reconciliation/dashboard" },
      { k: "worklist", ic: "⊟", label: "Worklist", href: "/finance/reconciliation", bdg: "7", bd: "red" },
      { k: "partial", ic: "≈", label: "Khớp 1 phần", href: "/finance/reconciliation?tab=PARTIAL", bdg: "23", bd: "warn" },
      { k: "matched", ic: "✓", label: "Đã khớp", href: "/finance/reconciliation?tab=MATCHED", bdg: "847", bd: "ok" },
      { k: "manual", ic: "⇄", label: "Khớp thủ công", href: "/finance/reconciliation/manual-match" },
    ],
  },
  {
    grp: "Sổ cái · GL",
    items: [
      { k: "gl", ic: "☰", label: "Bút toán", href: "/finance/dashboard" },
      { k: "txns", ic: "≋", label: "Giao dịch", href: "/finance/transactions" },
      { k: "coa", ic: "⛯", label: "Cây tài khoản", href: "/finance/master-data?tab=accounts" },
      { k: "periods", ic: "⊾", label: "Kỳ kế toán", href: "/finance/dashboard?tab=fiscal-periods", bdg: "01/26", bd: "info" },
      { k: "fa", ic: "⛁", label: "Tài sản cố định", href: "/finance/master-data?tab=fixed-assets" },
    ],
  },
  {
    grp: "AR · AP · Ngân quỹ",
    items: [
      { k: "ar", ic: "↥", label: "Phải thu (AR)", href: "/finance/ar", bdg: "42", bd: "warn" },
      { k: "ap", ic: "↧", label: "Phải trả (AP)", href: "/finance/ap", bdg: "18" },
      { k: "treasury", ic: "⛃", label: "Ngân quỹ · Cash", href: "/finance/cash" },
      { k: "fx", ic: "⇋", label: "Tỉ giá · FX", href: "/finance/fx" },
    ],
  },
  {
    grp: "Nhập · Đầu vào",
    items: [
      { k: "import", ic: "⇪", label: "Import sao kê", href: "/finance/reconciliation/import" },
      { k: "txn-import", ic: "⇪", label: "Import giao dịch", href: "/finance/transactions/import" },
      { k: "sources", ic: "⛁", label: "Nguồn dữ liệu", href: "/finance/reconciliation/import?sources=1" },
      { k: "rules", ic: "⚙", label: "Bộ luật khớp", href: "/finance/reconciliation/rules", bdg: "12", bd: "ok" },
    ],
  },
  {
    grp: "Báo cáo · Thuế",
    items: [
      { k: "reports", ic: "⎙", label: "Báo cáo tài chính", href: "/finance/dashboard?tab=reports" },
      { k: "tax", ic: "§", label: "Thuế GTGT & TNDN", href: "/finance/dashboard?tab=tax" },
      { k: "runs", ic: "⟳", label: "Phiên chạy", href: "/finance/reconciliation/runs" },
      { k: "audit", ic: "☷", label: "Nhật ký kiểm toán", href: "/finance/reconciliation/audit" },
    ],
  },
  {
    grp: "Cấu hình",
    items: [
      { k: "master", ic: "⛯", label: "Master data", href: "/finance/master-data" },
      { k: "users", ic: "⚇", label: "Người dùng & RBAC", href: "/finance/master-data?tab=users" },
    ],
  },
];

const LABELS: Record<string, Record<Locale, string>> = {
  "Tài chính · Đối soát": { vi: "Tài chính · Đối soát", en: "Finance · Reconciliation" },
  "Tổng quan": { vi: "Tổng quan", en: "Overview" },
  "Worklist": { vi: "Worklist", en: "Worklist" },
  "Khớp 1 phần": { vi: "Khớp 1 phần", en: "Partial Match" },
  "Đã khớp": { vi: "Đã khớp", en: "Matched" },
  "Khớp thủ công": { vi: "Khớp thủ công", en: "Manual Match" },
  "Sổ cái · GL": { vi: "Sổ cái · GL", en: "General Ledger · GL" },
  "Bút toán": { vi: "Bút toán", en: "Journal Entries" },
  "Giao dịch": { vi: "Giao dịch", en: "Transactions" },
  "Cây tài khoản": { vi: "Cây tài khoản", en: "Chart of Accounts" },
  "Kỳ kế toán": { vi: "Kỳ kế toán", en: "Fiscal Periods" },
  "Tài sản cố định": { vi: "Tài sản cố định", en: "Fixed Assets" },
  "AR · AP · Ngân quỹ": { vi: "AR · AP · Ngân quỹ", en: "AR · AP · Treasury" },
  "Phải thu (AR)": { vi: "Phải thu (AR)", en: "Accounts Receivable (AR)" },
  "Phải trả (AP)": { vi: "Phải trả (AP)", en: "Accounts Payable (AP)" },
  "Ngân quỹ · Cash": { vi: "Ngân quỹ · Cash", en: "Cash Management" },
  "Tỉ giá · FX": { vi: "Tỉ giá · FX", en: "FX Rates" },
  "Nhập · Đầu vào": { vi: "Nhập · Đầu vào", en: "Input · Imports" },
  "Import sao kê": { vi: "Import sao kê", en: "Import Bank Statement" },
  "Import giao dịch": { vi: "Import giao dịch", en: "Import Transactions" },
  "Nguồn dữ liệu": { vi: "Nguồn dữ liệu", en: "Data Sources" },
  "Bộ luật khớp": { vi: "Bộ luật khớp", en: "Matching Rules" },
  "Báo cáo · Thuế": { vi: "Báo cáo · Thuế", en: "Reports · Tax" },
  "Báo cáo tài chính": { vi: "Báo cáo tài chính", en: "Financial Reports" },
  "Thuế GTGT & TNDN": { vi: "Thuế GTGT & TNDN", en: "VAT & CIT" },
  "Phiên chạy": { vi: "Phiên chạy", en: "Runs" },
  "Nhật ký kiểm toán": { vi: "Nhật ký kiểm toán", en: "Audit Log" },
  "Cấu hình": { vi: "Cấu hình", en: "Configuration" },
  "Master data": { vi: "Master data", en: "Master Data" },
  "Người dùng & RBAC": { vi: "Người dùng & RBAC", en: "Users & RBAC" },
  "Đối soát": { vi: "Đối soát", en: "Reconciliation" },
  "Nhập liệu": { vi: "Nhập liệu", en: "Imports" },
  "Lịch sử": { vi: "Lịch sử", en: "History" },
  "Sổ cái": { vi: "Sổ cái", en: "Ledger" },
  "Báo cáo": { vi: "Báo cáo", en: "Reports" },
  "Ngân quỹ": { vi: "Ngân quỹ", en: "Treasury" },
  "Phải thu": { vi: "Phải thu", en: "Receivables" },
  "Phải trả": { vi: "Phải trả", en: "Payables" },
  "Hệ thống": { vi: "Hệ thống", en: "System" },
  "Workspace": { vi: "Workspace", en: "Workspace" },
};

function tx(label: string, locale: Locale) {
  return LABELS[label]?.[locale] ?? label;
}

function getActiveKey(pathname: string, tab: string | null): string {
  if (pathname === "/finance/reconciliation/dashboard") return "dashboard";
  if (pathname === "/finance/reconciliation/import") return tab === "sources" || tab === "1" ? "sources" : "import";
  if (pathname === "/finance/transactions/import") return "txn-import";
  if (pathname === "/finance/reconciliation/manual-match") return "manual";
  if (pathname === "/finance/reconciliation/rules") return "rules";
  if (pathname === "/finance/reconciliation/runs") return "runs";
  if (pathname === "/finance/reconciliation/audit") return "audit";
  if (pathname.startsWith("/finance/dashboard")) {
    if (tab === "fiscal-periods") return "periods";
    if (tab === "reports") return "reports";
    if (tab === "tax") return "tax";
    return "gl";
  }
  if (pathname.startsWith("/finance/master-data")) {
    if (tab === "accounts") return "coa";
    if (tab === "fixed-assets") return "fa";
    if (tab === "fx") return "fx";
    if (tab === "users") return "users";
    return "master";
  }
  if (pathname === "/finance/transactions") return "txns";
  if (pathname.startsWith("/finance/ar")) return "ar";
  if (pathname.startsWith("/finance/ap")) return "ap";
  if (pathname.startsWith("/finance/cash") || pathname.startsWith("/executive/liquidity")) return "treasury";
  if (pathname.startsWith("/finance/fx")) return "fx";
  if (pathname === "/finance/reconciliation") {
    if (tab === "PARTIAL") return "partial";
    if (tab === "MATCHED") return "matched";
    return "worklist";
  }
  if (pathname.startsWith("/finance/reconciliation/")) return "worklist";
  return "dashboard";
}

function getCrumb(pathname: string, tab: string | null): string[] {
  if (pathname === "/finance/reconciliation/dashboard") return ["Đối soát", "Tổng quan"];
  if (pathname === "/finance/reconciliation") {
    if (tab === "PARTIAL") return ["Đối soát", "Khớp 1 phần"];
    if (tab === "MATCHED") return ["Đối soát", "Đã khớp"];
    return ["Đối soát", "Worklist"];
  }
  if (pathname === "/finance/reconciliation/import") {
    if (tab === "sources" || tab === "1") return ["Nhập liệu", "Nguồn dữ liệu"];
    return ["Nhập liệu", "Import sao kê"];
  }
  if (pathname === "/finance/transactions/import") return ["Nhập liệu", "Import giao dịch"];
  if (pathname === "/finance/reconciliation/manual-match") return ["Đối soát", "Khớp thủ công"];
  if (pathname === "/finance/reconciliation/rules") return ["Nhập liệu", "Bộ luật khớp"];
  if (pathname === "/finance/reconciliation/runs") return ["Lịch sử", "Phiên chạy"];
  if (pathname === "/finance/reconciliation/audit") return ["Lịch sử", "Nhật ký kiểm toán"];
  if (pathname.startsWith("/finance/dashboard")) {
    if (tab === "fiscal-periods") return ["Sổ cái", "Kỳ kế toán"];
    if (tab === "reports") return ["Báo cáo", "Báo cáo tài chính"];
    if (tab === "tax") return ["Báo cáo", "Thuế GTGT & TNDN"];
    return ["Sổ cái", "Bút toán"];
  }
  if (pathname.startsWith("/finance/master-data")) {
    if (tab === "accounts") return ["Sổ cái", "Cây tài khoản"];
    if (tab === "fixed-assets") return ["Sổ cái", "Tài sản cố định"];
    if (tab === "fx") return ["Ngân quỹ", "Tỉ giá FX"];
    if (tab === "users") return ["Cấu hình", "Người dùng & RBAC"];
    return ["Hệ thống", "Master data"];
  }
  if (pathname === "/finance/transactions") return ["Sổ cái", "Giao dịch"];
  if (pathname.startsWith("/finance/ar")) return ["AR · AP", "Phải thu", "Aging"];
  if (pathname.startsWith("/finance/ap")) return ["AR · AP", "Phải trả", "Payment forecast"];
  if (pathname.startsWith("/finance/cash")) return ["Ngân quỹ", "Cash"];
  if (pathname.startsWith("/finance/fx")) return ["Ngân quỹ", "Tỉ giá FX"];
  return ["Workspace"];
}

function Brand() {
  return (
    <div className="brand">
      <div className="brand-mark">I</div>
      <span>IFRMARS</span>
      <span
        style={{
          fontFamily: "var(--mono)",
          fontWeight: 500,
          fontSize: 10,
          letterSpacing: ".16em",
          color: "var(--t3)",
          marginLeft: 4,
          fontStyle: "normal",
        }}
      >
        · LEDGER X
      </span>
    </div>
  );
}

function TopBar({ crumb }: { crumb?: string[] }) {
  const router = useRouter();
  const logout = useAuthStore((s) => s.logout);
  const user = useAuthStore((s) => s.user);
  const { locale, formatDate } = useLanguage();
  const now = new Date();
  const timeStr = formatDate(now, { day: "2-digit", month: "2-digit", year: "2-digit", hour: "2-digit", minute: "2-digit" }).replace(",", " ·");

  const handleLogout = async () => {
    await logout();
    router.push("/auth");
  };

  const initials = user?.email?.slice(0, 2).toUpperCase() ?? "NT";

  return (
    <div className="tb">
      <Brand />
      <div className="tb-div" />
      <span className="tb-pill">● PROD · VND</span>
      {crumb && crumb.length > 0 && (
        <>
          <div className="tb-div" />
          <div className="tb-crumb">
            {crumb.map((c, i) => (
              <span key={i} style={{ display: "flex", alignItems: "center", gap: 6 }}>
                {i > 0 && <span style={{ opacity: 0.4, fontWeight: 400 }}>/</span>}
                <span style={i === crumb.length - 1 ? { color: "var(--t0)", fontWeight: 600 } : {}}>{tx(c, locale)}</span>
              </span>
            ))}
          </div>
        </>
      )}
      <div className="tb-right">
        <LanguageToggle theme="finance" />
        <div className="tb-search-wrap">
          <input className="tb-search" placeholder={locale === "vi" ? "Tìm txn_ref, INV, MERCHANT..." : "Search txn_ref, INV, MERCHANT..."} />
        </div>
        <span className="tb-time">{timeStr} ICT</span>
        <button className="tb-iconbtn" title={locale === "vi" ? "Trợ giúp" : "Help"}>?</button>
        <button className="tb-iconbtn" title="Notifications">
          ⌬<span className="nb-dot" />
        </button>
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 9,
            paddingLeft: 6,
            borderLeft: "1px solid var(--border)",
            minWidth: 0,
          }}
        >
          <div className="tb-avatar" title={user?.email ?? ""}>
            {initials}
          </div>
          <div style={{ lineHeight: 1.15, minWidth: 0, cursor: "pointer" }} onClick={handleLogout} title={locale === "vi" ? "Đăng xuất" : "Sign out"}>
            <div
              style={{
                fontSize: 11.5,
                color: "var(--t0)",
                fontWeight: 600,
                whiteSpace: "nowrap",
                overflow: "hidden",
                textOverflow: "ellipsis",
                maxWidth: 150,
              }}
            >
              {user?.email?.split("@")[0] ?? (locale === "vi" ? "Người dùng" : "User")}
            </div>
            <div style={{ fontSize: 9.5, color: "var(--t3)", fontWeight: 500, letterSpacing: ".02em" }}>
              {locale === "vi" ? "Kế toán trưởng" : "Chief Accountant"}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

function Sidebar({ active }: { active: string }) {
  const user = useAuthStore((s) => s.user);
  const { locale } = useLanguage();
  const { data: summary } = useReconciliationSummary();
  const isAuthed = Boolean(user);
  const worklistCount = (summary?.unmatched ?? 0) + (summary?.partial ?? 0);
  const dynamicBadges: Record<string, string | undefined> = {
    worklist: isAuthed && worklistCount > 0 ? String(worklistCount) : undefined,
    partial: isAuthed && summary?.partial ? String(summary.partial) : undefined,
    matched: isAuthed && summary?.matched ? String(summary.matched) : undefined,
  };

  return (
    <div className="sb">
      {NAV.map((group) => (
        <div className="sb-grp" key={group.grp}>
          <div className="sb-lbl">{tx(group.grp, locale)}</div>
          <div style={{ display: "flex", flexDirection: "column", gap: 1 }}>
            {group.items.map((item) => {
              const badge = dynamicBadges[item.k] ?? item.bdg;
              return (
                <Link key={item.k} href={item.href} className={"sb-item" + (active === item.k ? " on" : "")}>
                  <span className="sb-ico">{item.ic}</span>
                  <span>{tx(item.label, locale)}</span>
                  {badge && (
                    <span className={"sb-bdg" + (item.bd === "warn" ? " warn" : item.bd === "ok" ? " ok" : item.bd === "info" ? " info" : "")}>
                      {badge}
                    </span>
                  )}
                </Link>
              );
            })}
          </div>
        </div>
      ))}
      <div className="sb-foot">
        <div className="row">
          <span className="dot" />
          DuckDB · 12 ms · healthy
        </div>
        <div className="row">
          <span className="dot" />
          Recon engine v3.4
        </div>
        <div className="row">
          <span className="dot warn" />
          {locale === "vi" ? "VCB import lag 2m" : "VCB import lag 2m"}
        </div>
      </div>
    </div>
  );
}

export function ReconShell({
  children,
  crumb: crumbOverride,
}: {
  children: React.ReactNode;
  crumb?: string[];
}) {
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const { locale } = useLanguage();
  const tab = searchParams.get("tab") ?? (searchParams.get("sources") ? "sources" : null);
  const active = getActiveKey(pathname, tab);
  const crumb = (crumbOverride ?? getCrumb(pathname, tab)).map((item) => tx(item, locale));

  return (
    <div className="scr" style={{ height: "100vh" }}>
      <TopBar crumb={crumb} />
      <div className="shell">
        <Sidebar active={active} />
        <div className="main">{children}</div>
      </div>
    </div>
  );
}

