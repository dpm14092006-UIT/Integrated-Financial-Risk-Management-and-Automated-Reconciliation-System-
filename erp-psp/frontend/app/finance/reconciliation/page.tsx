"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";

import {
  useImportStatement,
  useReconciliationItems,
  useResolveItem,
  type ReconciliationItem,
} from "../../../hooks/useReconciliation";
import { PartialMatchModal } from "../../../components/finance/PartialMatchModal";
import { reconciliationService } from "../../../lib/services";
import { formatVND, formatUSD } from "../../../lib/formatters";

type Tab = "UNMATCHED" | "PARTIAL" | "MATCHED" | "REJECTED";

const TABS: { key: Tab; label: string; bdClass?: string }[] = [
  { key: "UNMATCHED", label: "Unmatched", bdClass: "red" },
  { key: "PARTIAL", label: "Partial match", bdClass: "warn" },
  { key: "MATCHED", label: "Đã khớp" },
  { key: "REJECTED", label: "Đã reject" },
];

export default function WorklistPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [activeTab, setActiveTab] = useState<Tab>("UNMATCHED");
  const [search, setSearch] = useState("");
  const [bankFilter, setBankFilter] = useState("Tất cả · 3");
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [matchingId, setMatchingId] = useState<string | null>(null);
  const [openedItem, setOpenedItem] = useState<ReconciliationItem | null>(null);

  useEffect(() => {
    const tab = searchParams.get("tab");
    if (tab === "PARTIAL") setActiveTab("PARTIAL");
    else if (tab === "MATCHED") setActiveTab("MATCHED");
    else setActiveTab("UNMATCHED");
  }, [searchParams]);

  useEffect(() => {
    const tab = searchParams.get("tab");
    if (tab === "PARTIAL") setActiveTab("PARTIAL");
    else if (tab === "MATCHED") setActiveTab("MATCHED");
    else setActiveTab("UNMATCHED");
  }, [searchParams]);

  const { data: items = [], isLoading, isError } = useReconciliationItems(activeTab === "REJECTED" ? "UNMATCHED" : activeTab);
  const resolveItem = useResolveItem();
  const { data: allCounts } = useQuery({
    queryKey: ["reconciliation", "ALL"],
    queryFn: () => reconciliationService.listResults({}),
  });

  const counts = useMemo(() => {
    const buckets: Record<Tab, number> = { MATCHED: 0, PARTIAL: 0, UNMATCHED: 0, REJECTED: 0 };
    const source = allCounts?.length ? allCounts : items;
    for (const it of source) {
      if (it.match_type === "MATCHED") buckets.MATCHED++;
      else if (it.match_type === "PARTIAL") buckets.PARTIAL++;
      else if (it.match_type === "UNMATCHED") buckets.UNMATCHED++;
    }
    return buckets;
  }, [allCounts, items]);

  const filtered = useMemo(() => {
    const q = search.toLowerCase();
    return items.filter((it) => {
      if (q && !`${it.txn_ref ?? ""} ${it.description ?? ""} ${it.bank ?? ""}`.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [items, search]);

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  };

  const selectedCount = selectedIds.size;
  const selectedItems = useMemo(
    () => filtered.filter((item) => selectedIds.has(item.id)),
    [filtered, selectedIds]
  );

  function itemAmount(item: ReconciliationItem) {
    const amount = Number(item.amount ?? 0);
    return Number.isFinite(amount) ? amount : 0;
  }

  function formatAmt(item: ReconciliationItem) {
    if (item.amount == null) return "—";
    const amount = itemAmount(item);
    return item.currency === "USD" ? formatUSD(amount) : formatVND(amount);
  }

  const resolveActionFor = (item: ReconciliationItem) => (
    item.match_type === "PARTIAL" ? "accept" : "manual"
  );

  const openItem = useCallback((item: ReconciliationItem) => {
    setOpenedItem(item);
  }, []);

  const closeOpenedItem = useCallback(() => {
    setOpenedItem(null);
  }, []);

  const openManualMatch = useCallback((item: ReconciliationItem) => {
    router.push(`/finance/reconciliation/manual-match?focus=${item.id}`);
  }, [router]);

  async function matchItem(item: ReconciliationItem) {
    if (item.match_type !== "PARTIAL" && item.match_type !== "UNMATCHED") return;
    if (item.match_type === "UNMATCHED") {
      openManualMatch(item);
      return;
    }
    setMatchingId(item.id);
    try {
      await resolveItem.mutateAsync({
        id: item.id,
        action: resolveActionFor(item),
        status: activeTab === "REJECTED" ? "UNMATCHED" : activeTab,
      });
      setSelectedIds((prev) => {
        const next = new Set(prev);
        next.delete(item.id);
        return next;
      });
    } catch (error) {
      console.error(error);
      window.alert("Không thể khớp mục này. Vui lòng thử lại hoặc mở khớp thủ công.");
    } finally {
      setMatchingId(null);
    }
  }

  async function matchSelected() {
    const candidates = selectedItems.filter((item) => item.match_type === "PARTIAL" || item.match_type === "UNMATCHED");
    for (const item of candidates) {
      await matchItem(item);
    }
  }

  async function sendSelectedToManual() {
    const candidates = selectedItems.filter((item) => item.match_type === "PARTIAL" || item.match_type === "UNMATCHED");
    try {
      for (const item of candidates) {
        setMatchingId(item.id);
        await resolveItem.mutateAsync({
          id: item.id,
          action: "manual",
          status: activeTab === "REJECTED" ? "UNMATCHED" : activeTab,
        });
      }
      setSelectedIds(new Set());
    } catch (error) {
      console.error(error);
      window.alert("Không thể chuyển các mục đã chọn sang khớp thủ công. Vui lòng thử lại.");
    } finally {
      setMatchingId(null);
    }
  }

  return (
    <>
      {/* page header */}
      <div className="ph">
        <div>
          <div className="ph-title">Worklist · {counts.UNMATCHED + counts.PARTIAL} mục cần xử lý</div>
          <div className="ph-sub">Sắp theo độ ưu tiên · cao nhất là giá trị lớn + tuổi giao dịch</div>
        </div>
        <div className="ph-act">
          <button className="bt" onClick={() => router.push("/finance/reconciliation/import")}>
            <span style={{ fontSize: 13 }}>↥</span> Import sao kê
          </button>
          <button className="bt blue" onClick={() => router.push("/finance/reconciliation/manual-match")}>
            <span style={{ fontSize: 13 }}>⇄</span> Khớp thủ công
          </button>
          <RunEngineButton />
        </div>
      </div>

      {/* tabs */}
      <div className="tabs">
        {TABS.map((tab) => (
          <div
            key={tab.key}
            className={"tab" + (activeTab === tab.key ? " on" : "")}
            onClick={() => {
              setActiveTab(tab.key);
              router.replace(tab.key === "UNMATCHED" ? "/finance/reconciliation" : `/finance/reconciliation?tab=${tab.key}`);
            }}
          >
            {tab.label}
            <span className={"ct" + (tab.bdClass ? " " + tab.bdClass : "")}>
              {counts[tab.key]}
            </span>
          </div>
        ))}
        <div style={{ marginLeft: "auto", display: "flex", alignItems: "center", gap: 8, padding: "0 18px", fontSize: 9.5, color: "var(--t3)", letterSpacing: ".05em" }}>
          CHU KỲ <b style={{ color: "var(--t1)", marginLeft: 4 }}><ClientDate /> · 06:00</b>
        </div>
      </div>

      {/* body */}
      <div style={{ flex: 1, overflow: "auto", padding: 14, display: "flex", flexDirection: "column", gap: 12 }}>

        {/* filter bar */}
        <div className="pn" style={{ flexShrink: 0 }}>
          <div className="r aic gap-2 p3" style={{ flexWrap: "wrap" }}>
            <div className="tb-search-wrap">
              <input
                className="tb-search"
                placeholder="Tìm txn_ref, mô tả, merchant…"
                style={{ width: 280 }}
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
            <FltSel label="Ngân hàng" v={bankFilter} />
            <FltSel label="Currency" v="VND · USD" />
            <FltSel label="Khoảng tiền" v="≥ ₫1M" />
            <FltSel label="Ngày" v="Hôm nay" />
            <FltSel label="Lý do" v="Tất cả 5 lý do" />
            <span style={{ marginLeft: "auto", fontSize: 10, color: "var(--t2)" }}>
              <b style={{ color: "var(--t0)" }}>{filtered.length}</b> mục
              {selectedCount > 0 && <> · <b style={{ color: "var(--t0)" }}>{selectedCount}</b> đã chọn</>}
              {" "}&nbsp;
              <span style={{ color: "var(--blue-d)", cursor: "pointer" }} onClick={() => { setSearch(""); setSelectedIds(new Set()); }}>
                Xóa lọc
              </span>
            </span>
          </div>
          {selectedCount > 0 && (
            <div className="r aic gap-2" style={{ padding: "8px 12px", borderTop: "1px solid var(--border)", background: "var(--bg2)" }}>
              <span style={{ fontSize: 10, color: "var(--t1)", fontWeight: 500 }}>HÀNG LOẠT ({selectedCount}):</span>
              <button className="bt sm green" onClick={matchSelected} disabled={resolveItem.isPending}>
                ✓ {resolveItem.isPending ? "Đang khớp..." : "Khớp với gợi ý AI"}
              </button>
              <button className="bt sm" onClick={sendSelectedToManual} disabled={resolveItem.isPending}>
                ⇄ Khớp thủ công
              </button>
              <button className="bt sm amber">≈ Đánh dấu cần chứng từ</button>
              <button className="bt sm red ghost">Reject + ghi note</button>
              <span style={{ marginLeft: "auto", fontSize: 9.5, color: "var(--t2)" }}>
                Sửa hàng loạt yêu cầu role <b>Accountant Lead</b>
              </span>
            </div>
          )}
        </div>

        {/* main table */}
        <div className="pn">
          <div className="table-scroll">
            <table className="tb-tbl">
            <thead>
              <tr>
                <th style={{ width: 32 }}>
                  <input
                    type="checkbox"
                    className="chk"
                    onChange={(e) => {
                      if (e.target.checked) setSelectedIds(new Set(filtered.map((f) => f.id)));
                      else setSelectedIds(new Set());
                    }}
                  />
                </th>
                <th>Ref nội bộ</th>
                <th>Ngày</th>
                <th className="num">Số tiền sổ</th>
                <th className="num">Số tiền sao kê</th>
                <th className="num">Δ</th>
                <th>Bank</th>
                <th>Mô tả · counterparty</th>
                <th>Lý do</th>
                <th>Gợi ý</th>
                <th>Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {isLoading && (
                <tr>
                  <td colSpan={11} style={{ padding: 32, textAlign: "center", color: "var(--t3)" }}>Đang tải...</td>
                </tr>
              )}
              {!isLoading && isError && (
                <tr>
                  <td colSpan={11} style={{ padding: 32, textAlign: "center", color: "var(--red-d)" }}>
                    Không tải được Worklist. Phiên đăng nhập có thể đã hết hạn, vui lòng đăng nhập lại.
                  </td>
                </tr>
              )}
              {!isLoading && !isError && filtered.length === 0 && (
                <tr>
                  <td colSpan={11} style={{ padding: 32, textAlign: "center", color: "var(--t3)" }}>
                    Không có mục nào trong tab này
                  </td>
                </tr>
              )}
              {filtered.map((item) => {
                const sel = selectedIds.has(item.id);
                const isPartial = item.match_type === "PARTIAL";
                const isUnmatched = item.match_type === "UNMATCHED";
                const canMatch = isPartial || isUnmatched;
                const isMatching = matchingId === item.id;
                return (
                  <tr key={item.id} className={sel ? "sel" : ""}>
                    <td>
                      <input
                        type="checkbox"
                        className="chk"
                        checked={sel}
                        onChange={() => toggleSelect(item.id)}
                      />
                    </td>
                    <td className="ref">
                      {item.txn_ref ?? item.transaction_id?.slice(0, 12) ?? item.id.slice(0, 12)}
                    </td>
                    <td className="muted">{item.date ?? "—"}</td>
                    <td className="num">{formatAmt(item)}</td>
                    <td className="num t-mute2">—</td>
                    <td className="num" style={{ color: isUnmatched ? "var(--red-d)" : isPartial ? "var(--amber-d)" : "var(--t1)", fontWeight: 500 }}>
                      {isPartial ? "±0.5%" : "—"}
                    </td>
                    <td>
                      <span style={{ fontSize: 9.5, fontWeight: 600, color: "var(--t1)" }}>
                        {item.bank ?? "—"}
                      </span>
                    </td>
                    <td className="muted" style={{ maxWidth: 220, overflow: "hidden", textOverflow: "ellipsis" }}>
                      {item.description ?? "—"}
                    </td>
                    <td>
                      <span className="chip d" style={{ background: "var(--bg2)", color: "var(--t1)" }}>
                        {isUnmatched ? "Thiếu sao kê" : isPartial ? "Sai số tiền" : "Đã khớp"}
                      </span>
                    </td>
                    <td>
                      {isPartial ? (
                        <span className="chip m">98% match</span>
                      ) : (
                        <span className="t-mute2">—</span>
                      )}
                    </td>
                    <td>
                      <div className="r gap-2">
                        <button
                          className="bt xs"
                          type="button"
                          onClick={() => openItem(item)}
                        >
                          Mở
                        </button>
                        {canMatch && (
                          <button
                            className="bt xs green"
                            type="button"
                            onClick={() => matchItem(item)}
                            disabled={resolveItem.isPending}
                            title={isUnmatched ? "Mở màn hình khớp thủ công cho mục này" : "Chấp nhận partial match"}
                          >
                            {isMatching ? "Đang..." : "Khớp"}
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
            </table>
          </div>
          {/* pagination */}
          <div className="r aic gap-3" style={{ padding: "10px 14px", borderTop: "1px solid var(--border)", fontSize: 10, color: "var(--t2)", background: "var(--bg2)" }}>
            <span>Hiển thị <b style={{ color: "var(--t0)" }}>1–{filtered.length}</b> / {filtered.length}</span>
            <span style={{ marginLeft: "auto" }}>
              Tổng giá trị unmatched:{" "}
              <b style={{ color: "var(--t0)", fontVariantNumeric: "tabular-nums" }}>
                {formatVND(filtered.filter((f) => f.match_type === "UNMATCHED").reduce((s, f) => s + itemAmount(f), 0))}
              </b>
            </span>
          </div>
        </div>

        {/* AI suggestions panel */}
        {selectedCount > 0 && (
          <div className="pn" style={{ borderColor: "var(--violet)", borderLeftWidth: 3 }}>
            <div className="pn-h">
              <div className="pn-t">Gợi ý AI · cho {selectedCount} mục đã chọn</div>
              <span className="pn-tag ai">XGBOOST · 0.91 conf</span>
              <span className="pn-st">Mô hình tự học từ 12.4k cặp đã khớp lịch sử</span>
              <div className="pn-act">
                <button className="bt xs">Giải thích</button>
                <button className="bt xs green">Áp dụng tất cả</button>
              </div>
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(3,1fr)", gap: 1, background: "var(--border)" }}>
              {filtered.filter((f) => selectedIds.has(f.id)).slice(0, 3).map((item) => (
                <SugCard
                  key={item.id}
                  txnRef={item.txn_ref ?? item.id.slice(0, 10)}
                  suggest="—"
                  why="Không tìm thấy candidate trên ±3 ngày"
                  conf={0}
                />
              ))}
            </div>
          </div>
        )}
      </div>
      {openedItem && (
        openedItem.match_type === "PARTIAL" ? (
          <PartialMatchModal item={openedItem} onClose={closeOpenedItem} />
        ) : (
          <UnmatchedItemModal
            item={openedItem}
            onClose={closeOpenedItem}
            onManualMatch={() => openManualMatch(openedItem)}
          />
        )
      )}
    </>
  );
}

function FltSel({ label, v }: { label: string; v: string }) {
  return (
    <button className="bt sm ghost" style={{ display: "inline-flex", alignItems: "center", gap: 8, paddingRight: 10 }}>
      <span className="t-mute2" style={{ fontSize: 9, letterSpacing: ".06em", textTransform: "uppercase" }}>{label}</span>
      <span style={{ color: "var(--t0)", fontWeight: 500 }}>{v}</span>
      <span style={{ color: "var(--t3)" }}>▾</span>
    </button>
  );
}

function SugCard({ txnRef, suggest, why, conf }: { txnRef: string; suggest: string; why: string; conf: number }) {
  const c = conf >= 80 ? "var(--green-d)" : conf >= 50 ? "var(--amber-d)" : "var(--red-d)";
  return (
    <div style={{ background: "var(--bg1)", padding: "12px 14px" }}>
      <div className="r aic gap-2" style={{ marginBottom: 6 }}>
        <span className="ref" style={{ fontSize: 11 }}>{txnRef}</span>
        <span style={{ color: "var(--t3)" }}>↦</span>
        <span style={{ fontSize: 11, fontWeight: 500, color: suggest === "—" ? "var(--t3)" : "var(--blue-d)" }}>{suggest}</span>
        <span className="mnum" style={{ marginLeft: "auto", fontSize: 11, color: c, fontWeight: 600 }}>{conf}%</span>
      </div>
      <div className="mb-bar" style={{ marginBottom: 8 }}>
        <div className="mb-fill" style={{ width: conf + "%", background: c }} />
      </div>
      <div style={{ fontSize: 10, color: "var(--t2)", lineHeight: 1.5 }}>{why}</div>
    </div>
  );
}

function RunEngineButton() {
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true);
    try {
      const today = new Date();
      const weekAgo = new Date(today.getTime() - 7 * 86_400_000);
      await reconciliationService.run({
        bank_code: "VCB",
        from_date: weekAgo.toISOString().slice(0, 10),
        to_date: today.toISOString().slice(0, 10),
      });
    } finally {
      setBusy(false);
    }
  };
  return (
    <button className="bt dark" onClick={run} disabled={busy}>
      <span style={{ fontSize: 13 }}>⟳</span>
      {busy ? "Đang chạy..." : "Run engine"}
    </button>
  );
}

function ClientDate() {
  const [d, setD] = useState("");
  useEffect(() => { setD(new Date().toLocaleDateString("vi-VN")); }, []);
  return <>{d}</>;
}

function UnmatchedItemModal({
  item,
  onClose,
  onManualMatch,
}: {
  item: ReconciliationItem;
  onClose: () => void;
  onManualMatch: () => void;
}) {
  const amount = item.amount == null
    ? "—"
    : item.currency === "USD"
      ? formatUSD(Number(item.amount))
      : formatVND(Number(item.amount));

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/50 p-6" onClick={onClose}>
      <div
        className="pn"
        style={{ width: "min(520px, 100%)", maxHeight: "calc(100vh - 48px)", overflow: "auto" }}
        onClick={(event) => event.stopPropagation()}
      >
        <div className="pn-h">
          <div className="pn-t">Chi tiết Worklist</div>
          <span className="pn-st">UNMATCHED</span>
          <div className="pn-act">
            <button className="bt xs ghost" type="button" onClick={onClose}>Đóng</button>
          </div>
        </div>
        <div style={{ padding: 16, display: "grid", gap: 12 }}>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: 10 }}>
            <DetailCell label="Ref" value={item.txn_ref ?? item.transaction_id ?? item.id} />
            <DetailCell label="Ngân hàng" value={item.bank ?? "—"} />
            <DetailCell label="Ngày" value={item.date ?? "—"} />
            <DetailCell label="Số tiền" value={amount} />
          </div>
          <DetailCell label="Mô tả" value={item.description ?? "Không có mô tả"} />
          <DetailCell
            label="Lý do"
            value={item.difference_reason ?? "Chưa tìm thấy bản ghi sao kê hoặc candidate phù hợp để auto-match"}
          />
          <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
            <button className="bt xs" type="button" onClick={onClose}>Để sau</button>
            <button className="bt xs green" type="button" onClick={onManualMatch}>Mở khớp thủ công</button>
          </div>
        </div>
      </div>
    </div>
  );
}

function DetailCell({ label, value }: { label: string; value: string }) {
  return (
    <div style={{ display: "grid", gap: 4 }}>
      <span style={{ fontSize: 10, color: "var(--t3)", letterSpacing: ".05em", textTransform: "uppercase" }}>{label}</span>
      <span style={{ fontSize: 12, color: "var(--t0)", lineHeight: 1.5 }}>{value}</span>
    </div>
  );
}
