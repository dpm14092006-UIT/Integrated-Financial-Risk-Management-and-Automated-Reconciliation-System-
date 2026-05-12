"use client";

import { usePathname, useRouter } from "next/navigation";
import Link from "next/link";
import { memo, useEffect, useMemo, useState } from "react";
import { useAuthStore } from "../../store/auth";

const NAV = [
  {
    grp: "Tài chính · Đối soát",
    items: [
      { k: "dashboard", ic: "◐", label: "Tổng quan", href: "/finance/reconciliation/dashboard" },
      { k: "worklist", ic: "⊟", label: "Worklist", href: "/finance/reconciliation", bdg: "7", bd: "red" },
      { k: "partial", ic: "≈", label: "Khớp một phần", href: "/finance/reconciliation?tab=PARTIAL", bdg: "23", bd: "warn" },
      { k: "matched", ic: "✓", label: "Đã khớp", href: "/finance/reconciliation?tab=MATCHED", bdg: "847", bd: "ok" },
      { k: "manual", ic: "⇄", label: "Khớp thủ công", href: "/finance/reconciliation/manual-match" },
    ],
  },
  {
    grp: "Sổ cái · GL",
    items: [
      { k: "gl", ic: "☰", label: "Bút toán", href: "/finance/dashboard" },
      { k: "coa", ic: "⛯", label: "Cây tài khoản", href: "/finance/master-data?tab=accounts" },
      { k: "periods", ic: "⊞", label: "Kỳ kế toán", href: "/finance/dashboard?tab=fiscal-periods", bdg: "01/26", bd: "info" },
      { k: "fa", ic: "⛁", label: "Tài sản cố định", href: "/finance/master-data?tab=fixed-assets" },
    ],
  },
  {
    grp: "AR · AP · Ngân quỹ",
    items: [
      { k: "ar", ic: "↥", label: "Phải thu (AR)", href: "/finance/ar", bdg: "42", bd: "warn" },
      { k: "ap", ic: "↧", label: "Phải trả (AP)", href: "/finance/ap", bdg: "18" },
      { k: "treasury", ic: "⛃", label: "Ngân quỹ · Cash", href: "/executive/liquidity" },
      { k: "fx", ic: "⇋", label: "Tỉ giá · FX", href: "/finance/master-data?tab=fx" },
    ],
  },
  {
    grp: "Nhập · Đầu vào",
    items: [
      { k: "import", ic: "⇪", label: "Import sao kê", href: "/finance/reconciliation/import" },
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

function getActiveKey(pathname: string, search = ""): string {
  if (pathname === "/finance/reconciliation/dashboard") return "dashboard";
  if (pathname === "/finance/reconciliation/import") return "import";
  if (pathname === "/finance/reconciliation/manual-match") return "manual";
  if (pathname === "/finance/reconciliation/rules") return "rules";
  if (pathname === "/finance/reconciliation/runs") return "runs";
  if (pathname === "/finance/reconciliation/audit") return "audit";
  if (pathname.startsWith("/finance/dashboard")) return "gl";
  if (pathname.startsWith("/finance/master-data")) return "master";
  if (pathname.startsWith("/finance/ar")) return "ar";
  if (pathname.startsWith("/finance/ap")) return "ap";
  if (pathname.startsWith("/executive/liquidity")) return "treasury";
  if (pathname === "/finance/reconciliation") {
    const tab = new URLSearchParams(search).get("tab");
    if (tab === "PARTIAL") return "partial";
    if (tab === "MATCHED") return "matched";
    return "worklist";
  }
  if (pathname.startsWith("/finance/reconciliation/")) return "worklist";
  return "dashboard";
}

function getCrumb(pathname: string, search = ""): string[] {
  if (pathname === "/finance/reconciliation") {
    const tab = new URLSearchParams(search).get("tab");
    if (tab === "PARTIAL") return ["Doi soat", "Khop mot phan"];
    if (tab === "MATCHED") return ["Doi soat", "Da khop"];
    return ["Doi soat", "Worklist"];
  }
  if (pathname === "/finance/reconciliation/dashboard") return ["Đối soát", "Tổng quan"];
  if (pathname === "/finance/reconciliation") return ["Đối soát", "Worklist"];
  if (pathname === "/finance/reconciliation/import") return ["Nhập liệu", "Import sao kê"];
  if (pathname === "/finance/reconciliation/manual-match") return ["Đối soát", "Khớp thủ công"];
  if (pathname === "/finance/reconciliation/rules") return ["Nhập liệu", "Bộ luật khớp"];
  if (pathname === "/finance/reconciliation/runs") return ["Lịch sử", "Phiên chạy"];
  if (pathname === "/finance/reconciliation/audit") return ["Lịch sử", "Nhật ký kiểm toán"];
  if (pathname.startsWith("/finance/dashboard")) return ["Sổ cái", "Bút toán", "Kỳ hiện tại"];
  if (pathname.startsWith("/finance/master-data")) return ["Hệ thống", "Master data"];
  if (pathname.startsWith("/finance/ar")) return ["AR · AP", "Phải thu", "Aging"];
  if (pathname.startsWith("/finance/ap")) return ["AR · AP", "Phải trả", "Payment forecast"];
  return ["Workspace"];
}

function Brand() {
  return (
    <div className="brand">
      <div className="brand-mark">S</div>
      <span>Sentinel</span>
      <span style={{ fontFamily: "var(--mono)", fontWeight: 500, fontSize: 10, letterSpacing: ".16em", color: "var(--t3)", marginLeft: 4, fontStyle: "normal" }}>
        · LEDGER X
      </span>
    </div>
  );
}

function TopBar({ crumb }: { crumb?: string[] }) {
  const router = useRouter();
  const logout = useAuthStore((s) => s.logout);
  const user = useAuthStore((s) => s.user);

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
                <span style={i === crumb.length - 1 ? { color: "var(--t0)", fontWeight: 600 } : {}}>{c}</span>
              </span>
            ))}
          </div>
        </>
      )}
      <div className="tb-right">
        <div className="tb-search-wrap">
          <input className="tb-search" placeholder="Tìm txn_ref, INV, MERCHANT…" />
        </div>
        <Clock />
        <button className="tb-iconbtn" title="Trợ giúp">?</button>
        <button className="tb-iconbtn" title="Notifications">
          ⌬<span className="nb-dot" />
        </button>
        <div style={{ display: "flex", alignItems: "center", gap: 9, paddingLeft: 6, borderLeft: "1px solid var(--border)", minWidth: 0 }}>
          <div className="tb-avatar" title={user?.email ?? ""}>{initials}</div>
          <div style={{ lineHeight: 1.15, minWidth: 0, cursor: "pointer" }}
          onClick={handleLogout}
          title="Đăng xuất"
        >
            <div style={{ fontSize: 11.5, color: "var(--t0)", fontWeight: 600, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", maxWidth: 150 }}>
              {user?.email?.split("@")[0] ?? "Nguyễn Thảo"}
            </div>
            <div style={{ fontSize: 9.5, color: "var(--t3)", fontWeight: 500, letterSpacing: ".02em" }}>Kế toán trưởng</div>
          </div>
        </div>
      </div>
    </div>
  );
}

const Clock = memo(function Clock() {
  const [timeStr, setTimeStr] = useState("");

  useEffect(() => {
    const tick = () => {
      setTimeStr(
        new Date()
          .toLocaleString("vi-VN", {
            day: "2-digit",
            month: "2-digit",
            year: "2-digit",
            hour: "2-digit",
            minute: "2-digit",
          })
          .replace(",", " ·")
      );
    };
    tick();
    const id = window.setInterval(tick, 30_000);
    return () => window.clearInterval(id);
  }, []);

  return <span className="tb-time">{timeStr} ICT</span>;
});

const Sidebar = memo(function Sidebar({ active }: { active: string }) {
  return (
    <div className="sb">
      {NAV.map((g) => (
        <div className="sb-grp" key={g.grp}>
          <div className="sb-lbl">{g.grp}</div>
            <div style={{ display: "flex", flexDirection: "column", gap: 1 }}>
            {g.items.map((it) => {
              return (
                <Link
                  key={it.k}
                  href={it.href}
                  prefetch
                  className={"sb-item" + (active === it.k ? " on" : "")}
                >
                  <span className="sb-ico">{it.ic}</span>
                  <span>{it.label}</span>
                  {it.bdg && (
                    <span className={"sb-bdg" + (it.bd === "warn" ? " warn" : it.bd === "ok" ? " ok" : it.bd === "info" ? " info" : "")}>
                      {it.bdg}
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
          VCB import lag 2m
        </div>
      </div>
    </div>
  );
});

export function ReconShell({
  children,
  crumb: crumbOverride,
}: {
  children: React.ReactNode;
  crumb?: string[];
}) {
  const pathname = usePathname();
  const router = useRouter();
  const [locationSearch, setLocationSearch] = useState("");
  const active = getActiveKey(pathname, locationSearch);
  const crumb = useMemo(() => crumbOverride ?? getCrumb(pathname, locationSearch), [crumbOverride, pathname, locationSearch]);

  useEffect(() => {
    const hrefs = Array.from(new Set(NAV.flatMap((group) => group.items.map((item) => item.href))));
    const prefetch = () => {
      for (const href of hrefs) router.prefetch(href);
    };

    const idle = window.requestIdleCallback;
    const cancelIdle = window.cancelIdleCallback;
    if (idle && cancelIdle) {
      const id = idle(prefetch, { timeout: 1500 });
      return () => cancelIdle(id);
    }

    const id = setTimeout(prefetch, 250);
    return () => clearTimeout(id);
  }, [router]);

  useEffect(() => {
    const syncSearch = () => setLocationSearch(window.location.search);
    const patchHistory = (method: "pushState" | "replaceState") => {
      const original = window.history[method];
      window.history[method] = function patchedHistoryMethod(...args) {
        const result = original.apply(this, args);
        window.dispatchEvent(new Event("sentinel:navigation"));
        return result;
      };
      return () => {
        window.history[method] = original;
      };
    };

    syncSearch();
    const restorePush = patchHistory("pushState");
    const restoreReplace = patchHistory("replaceState");
    window.addEventListener("popstate", syncSearch);
    window.addEventListener("sentinel:navigation", syncSearch);
    return () => {
      restorePush();
      restoreReplace();
      window.removeEventListener("popstate", syncSearch);
      window.removeEventListener("sentinel:navigation", syncSearch);
    };
  }, []);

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
