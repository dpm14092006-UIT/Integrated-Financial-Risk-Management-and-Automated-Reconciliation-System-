"use client";

import { usePathname, useRouter } from "next/navigation";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { reconciliationService } from "../../lib/services";
import { useAuthStore } from "../../store/auth";

const NAV = [
  {
    grp: "Đối soát",
    items: [
      { k: "dashboard", ic: "⌂", label: "Tổng quan", href: "/finance/reconciliation/dashboard" },
      { k: "worklist", ic: "⊟", label: "Worklist", href: "/finance/reconciliation", bdg: "7", bd: "red" },
      { k: "import", ic: "↥", label: "Import sao kê", href: "/finance/reconciliation/import" },
      { k: "manual", ic: "⇄", label: "Khớp thủ công", href: "/finance/reconciliation/manual-match" },
    ],
  },
  {
    grp: "Nhập liệu",
    items: [
      { k: "rules", ic: "⚙", label: "Bộ luật khớp", href: "/finance/reconciliation/rules", bdg: "12", bd: "ok" },
      { k: "ledger", ic: "⊞", label: "Sổ cái / Ledger", href: "/finance/dashboard" },
    ],
  },
  {
    grp: "Lịch sử",
    items: [
      { k: "runs", ic: "⟳", label: "Phiên chạy", href: "/finance/reconciliation/runs" },
      { k: "audit", ic: "☷", label: "Nhật ký kiểm toán", href: "/finance/reconciliation/audit" },
    ],
  },
  {
    grp: "Hệ thống",
    items: [
      { k: "master", ic: "⛯", label: "Master data", href: "/finance/master-data" },
      { k: "executive", ic: "◈", label: "Executive console", href: "/executive/overview" },
    ],
  },
];

function getActiveKey(pathname: string): string {
  if (pathname === "/finance/reconciliation/dashboard") return "dashboard";
  if (pathname === "/finance/reconciliation/import") return "import";
  if (pathname === "/finance/reconciliation/manual-match") return "manual";
  if (pathname === "/finance/reconciliation/rules") return "rules";
  if (pathname === "/finance/reconciliation/runs") return "runs";
  if (pathname === "/finance/reconciliation/audit") return "audit";
  if (pathname.startsWith("/finance/dashboard")) return "ledger";
  if (pathname.startsWith("/finance/master-data")) return "master";
  if (pathname.startsWith("/executive")) return "executive";
  if (pathname === "/finance/reconciliation" || pathname.startsWith("/finance/reconciliation/")) return "worklist";
  return "dashboard";
}

function getCrumb(pathname: string): string[] {
  if (pathname === "/finance/reconciliation/dashboard") return ["Đối soát", "Tổng quan"];
  if (pathname === "/finance/reconciliation") return ["Đối soát", "Worklist"];
  if (pathname === "/finance/reconciliation/import") return ["Nhập liệu", "Import sao kê"];
  if (pathname === "/finance/reconciliation/manual-match") return ["Đối soát", "Khớp thủ công"];
  if (pathname === "/finance/reconciliation/rules") return ["Nhập liệu", "Bộ luật khớp"];
  if (pathname === "/finance/reconciliation/runs") return ["Lịch sử", "Phiên chạy"];
  if (pathname === "/finance/reconciliation/audit") return ["Lịch sử", "Nhật ký kiểm toán"];
  if (pathname.startsWith("/finance/dashboard")) return ["Finance", "Sổ cái / Ledger"];
  if (pathname.startsWith("/finance/master-data")) return ["Hệ thống", "Master data"];
  if (pathname.startsWith("/finance/ar")) return ["Finance", "AR / Invoices"];
  if (pathname.startsWith("/finance/ap")) return ["Finance", "AP / Bills"];
  return ["Workspace"];
}

function Brand() {
  return (
    <div className="brand">
      <div className="brand-mark">Đ</div>
      <span>ĐỐI SOÁT</span>
      <span style={{ fontFamily: "var(--mono)", fontWeight: 400, fontSize: 9.5, letterSpacing: ".18em", color: "var(--t3)", marginLeft: 2 }}>
        / LEDGER•X
      </span>
    </div>
  );
}

function TopBar({ crumb }: { crumb?: string[] }) {
  const router = useRouter();
  const logout = useAuthStore((s) => s.logout);
  const user = useAuthStore((s) => s.user);
  const now = new Date();
  const timeStr = now.toLocaleString("vi-VN", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }).replace(",", " ·");

  const handleLogout = async () => {
    await logout();
    router.push("/auth");
  };

  const initials = user?.email?.slice(0, 2).toUpperCase() ?? "NT";

  return (
    <div className="tb">
      <Brand />
      <div className="tb-div" />
      <span className="tb-pill">PROD · VND</span>
      {crumb && crumb.length > 0 && (
        <>
          <div className="tb-div" />
          <div className="tb-crumb">
            {crumb.map((c, i) => (
              <span key={i} style={{ display: "flex", alignItems: "center", gap: 6 }}>
                {i > 0 && <span style={{ opacity: 0.5 }}>›</span>}
                <span style={i === crumb.length - 1 ? { color: "var(--t1)", fontWeight: 500 } : {}}>{c}</span>
              </span>
            ))}
          </div>
        </>
      )}
      <div className="tb-right">
        <div className="tb-search-wrap">
          <input className="tb-search" placeholder="Tìm txn_ref, INV, MERCHANT…" />
        </div>
        <span className="tb-time">{timeStr} ICT</span>
        <button className="tb-iconbtn" title="Notifications">
          ⌬<span className="nb-dot" />
        </button>
        <div className="tb-avatar" title={user?.email ?? ""}>{initials}</div>
        <span
          style={{ fontSize: 10.5, color: "var(--t2)", cursor: "pointer" }}
          onClick={handleLogout}
          title="Đăng xuất"
        >
          {user?.email?.split("@")[0] ?? "Nguyễn Thảo"}
        </span>
      </div>
    </div>
  );
}

function Sidebar({ active }: { active: string }) {
  const user = useAuthStore((s) => s.user);
  const { data: reconItems = [] } = useQuery({
    queryKey: ["reconciliation", "ALL"],
    queryFn: () => reconciliationService.listResults({}),
    enabled: Boolean(user),
  });
  const worklistCount = reconItems.filter((item) => item.match_type === "UNMATCHED" || item.match_type === "PARTIAL").length;

  return (
    <div className="sb">
      {NAV.map((g) => (
        <div className="sb-grp" key={g.grp}>
          <div className="sb-lbl">{g.grp}</div>
          <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
            {g.items.map((it) => {
              const badge = it.k === "worklist" ? (worklistCount > 0 ? String(worklistCount) : undefined) : it.bdg;
              return (
                <Link
                  key={it.k}
                  href={it.href}
                  className={"sb-item" + (active === it.k ? " on" : "")}
                >
                  <span className="sb-ico">{it.ic}</span>
                  <span>{it.label}</span>
                  {badge && (
                    <span className={"sb-bdg" + (it.bd === "warn" ? " warn" : it.bd === "ok" ? " ok" : "")}>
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
          DuckDB · 12ms
        </div>
        <div className="row">
          <span className="dot" />
          Recon engine v3.4
        </div>
        <div className="row">
          <span className="dot warn" />
          VCB import lag 2m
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
  const active = getActiveKey(pathname);
  const crumb = crumbOverride ?? getCrumb(pathname);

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
