"use client";

import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { FileText, Plus } from "lucide-react";

import AmountDisplay from "../../../components/shared/AmountDisplay";
import DataTable from "../../../components/ui/DataTable";
import { Button } from "../../../components/ui/Button";
import { PostJournalModal } from "../../../components/finance/PostJournalModal";
import { ledgerService, type StatementRow, type TrialBalanceRow } from "../../../lib/services";
import { formatDate, formatVND } from "../../../lib/formatters";

const FALLBACK_ROWS: TrialBalanceRow[] = [
  { code: "1111", name: "Tiền mặt", account_type: "ASSET", total_debit: 12_000_000_000, total_credit: 1_000_000_000, net_balance: 11_000_000_000 },
  { code: "1121", name: "VCB VND", account_type: "ASSET", total_debit: 540_000_000_000, total_credit: 210_000_000_000, net_balance: 330_000_000_000 },
  { code: "1122", name: "Citibank USD", account_type: "ASSET", total_debit: 96_000_000_000, total_credit: 34_000_000_000, net_balance: 62_000_000_000 },
  { code: "131", name: "Merchant Receivable", account_type: "ASSET", total_debit: 82_000_000_000, total_credit: 51_000_000_000, net_balance: 31_000_000_000 },
  { code: "331", name: "Merchant Payable", account_type: "LIABILITY", total_debit: 20_000_000_000, total_credit: 57_500_000_000, net_balance: -37_500_000_000 },
  { code: "511", name: "Transaction Fee Revenue", account_type: "REVENUE", total_debit: 0, total_credit: 19_400_000_000, net_balance: -19_400_000_000 },
  { code: "611", name: "Acquiring Bank Fee", account_type: "EXPENSE", total_debit: 8_600_000_000, total_credit: 0, net_balance: 8_600_000_000 },
];

const JOURNALS = [
  { jv: "JV-2605-0142", d: "11/05", m: "VCB MDR · FT26051102", dr: "6111", cr: "1121", a: "62.500", src: "RECON · AUTO", st: "m" },
  { jv: "JV-2605-0141", d: "11/05", m: "Doanh thu payout · ABC", dr: "1311", cr: "5111", a: "12.500.000", src: "ERP", st: "m" },
  { jv: "JV-2605-0140", d: "11/05", m: "Lương kỳ 1 · TNHH MAI ANH", dr: "3341", cr: "1121", a: "14.300.000", src: "HRMS", st: "m" },
  { jv: "JV-2605-0139", d: "10/05", m: "Hoàn thuế GTGT T04/26", dr: "1121", cr: "13311", a: "2.700.000", src: "RECON · AUTO", st: "m" },
  { jv: "JV-2605-0138", d: "10/05", m: "INTL settlement REF 882", dr: "1122", cr: "1311", a: "22.000 $", src: "CTB", st: "p" },
  { jv: "JV-2605-0137", d: "10/05", m: "Khấu hao TSCĐ T5/26", dr: "6427", cr: "2141", a: "48.250.000", src: "FA · auto", st: "m" },
  { jv: "JV-2605-0136", d: "09/05", m: "Trích BHXH · 22% lương", dr: "6422", cr: "3382", a: "11.250.000", src: "HRMS", st: "m" },
  { jv: "JV-2605-0135", d: "09/05", m: "Mua NVL · CTY X", dr: "1521", cr: "3311", a: "27.200.000", src: "PO-2605-008", st: "m" },
  { jv: "JV-2605-0134", d: "09/05", m: "Withdraw USDT · TRC20", dr: "1283", cr: "1121", a: "420 USDT", src: "BNB", st: "u" },
];

export default function FinanceDashboard() {
  const [asOf, setAsOf] = useState(new Date().toISOString().slice(0, 10));
  const [currency, setCurrency] = useState("VND");
  const [journalOpen, setJournalOpen] = useState(false);
  const [statementAccount, setStatementAccount] = useState<TrialBalanceRow | null>(null);

  const { data } = useQuery({
    queryKey: ["trial-balance", asOf, currency],
    queryFn: () => ledgerService.getTrialBalance(asOf, currency),
    retry: 1,
  });

  const rows = data?.rows?.length ? data.rows : FALLBACK_ROWS;
  const totals = useMemo(() => {
    const debit = data?.total_debit ?? rows.reduce((sum, r) => sum + r.total_debit, 0);
    const credit = data?.total_credit ?? rows.reduce((sum, r) => sum + r.total_credit, 0);
    const unmatched = Math.abs(debit - credit);
    return { debit, credit, unmatched, balanced: unmatched < 0.01 };
  }, [rows, data]);

  const typeTotals = useMemo(
    () =>
      ["ASSET", "LIABILITY", "EQUITY", "REVENUE", "EXPENSE"].map((type) => ({
        type,
        rows: rows.filter((row) => row.account_type === type),
      })),
    [rows]
  );

  return (
    <>
      <div className="ph">
        <div>
          <div className="ph-title">Sổ cái · General Ledger</div>
          <div className="ph-sub">
            Kỳ 05/2026 đang mở · {JOURNALS.length.toLocaleString("vi-VN")} bút toán mới · cân đối tự động sau mỗi recon run.
            Đóng kỳ vào 05/06/2026.
          </div>
        </div>
        <div className="ph-act">
          <div className="seg">
            <div className="seg-i on">Đang mở</div>
            <div className="seg-i">Đã đóng</div>
            <div className="seg-i">Mọi kỳ</div>
          </div>
          <input type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} className="journal-input" style={{ width: 150 }} />
          <select value={currency} onChange={(e) => setCurrency(e.target.value)} className="journal-input" style={{ width: 88 }}>
            <option>VND</option>
            <option>USD</option>
            <option>USDT</option>
          </select>
          <button className="bt">↗ Xuất XBRL</button>
          <button className="bt dark" onClick={() => setJournalOpen(true)}>
            <Plus size={13} /> Bút toán thủ công
          </button>
        </div>
      </div>

      <div className="erp-body gl">
        <div className="c gap-3" style={{ minWidth: 0 }}>
          <div className="kpi-grid" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(170px,1fr))" }}>
            <Kpi l="Tổng debit" v={shortVnd(totals.debit)} tone="" sub="↑ 8,2% vs T-1" up />
            <Kpi l="Tổng credit" v={shortVnd(totals.credit)} tone="green" sub={totals.balanced ? "khớp · cân đối" : "lệch cần rà soát"} />
            <Kpi l="Chưa khớp" v={shortVnd(totals.unmatched)} tone={totals.balanced ? "green" : "amber"} sub={totals.balanced ? "0 dòng trọng yếu" : "ưu tiên kiểm tra"} />
            <Kpi l="Bút toán hôm nay" v={String(JOURNALS.length)} tone="" sub="auto 8 · thủ công 1" />
          </div>

          <div className="pn">
            <div className="pn-h">
              <div className="pn-t">Nhật ký bút toán · 30 mới nhất</div>
              <span className="pn-tag info">PERIOD 05/26</span>
              <div className="pn-act">
                <button className="bt xs ghost">Lọc</button>
                <button className="bt xs ghost">⤓ CSV</button>
              </div>
            </div>
            <div className="table-scroll">
              <table className="tb-tbl">
                <thead>
                  <tr><th>JV</th><th>Ngày</th><th>Diễn giải</th><th>TK Nợ</th><th>TK Có</th><th className="num">Số tiền</th><th>Nguồn</th><th>Trạng thái</th></tr>
                </thead>
                <tbody>
                  {JOURNALS.map((entry) => <JournalRow key={entry.jv} {...entry} />)}
                </tbody>
              </table>
            </div>
          </div>

          <div className="pn">
            <div className="pn-h">
              <div className="pn-t">Cân đối tài khoản · Trial Balance</div>
              <span className="pn-st">Bấm vào dòng để mở sổ chi tiết</span>
            </div>
            <div className="table-scroll">
              <table className="tb-tbl">
                <thead>
                  <tr><th>Tài khoản</th><th>Tên tài khoản</th><th>Loại</th><th className="num">Debit</th><th className="num">Credit</th><th className="num">Số dư</th></tr>
                </thead>
                <tbody>
                  {rows.map((row) => (
                    <tr key={row.code} onClick={() => setStatementAccount(row)} style={{ cursor: "pointer" }}>
                      <td className="ref">{row.code}</td>
                      <td style={{ color: "var(--t0)", fontWeight: 600 }}>{row.name}</td>
                      <td><span className="chip d">{row.account_type}</span></td>
                      <td className="num">{formatVND(row.total_debit)}</td>
                      <td className="num">{formatVND(row.total_credit)}</td>
                      <td className="num" style={{ color: row.net_balance < 0 ? "var(--red-d)" : "var(--green-d)", fontWeight: 700 }}>{formatVND(row.net_balance)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>

        <div className="c gap-3" style={{ minWidth: 0 }}>
          <div className="pn">
            <div className="pn-h"><div className="pn-t">Đóng kỳ 05/2026</div><span className="pn-tag warn">T-25 ngày</span></div>
            <div className="p4 c gap-3">
              <CheckRow l="Đối soát ngân hàng" v="97,3%" ok />
              <CheckRow l="AR aging cập nhật" v="42 hđ" ok />
              <CheckRow l="AP duyệt thanh toán" v="18 hđ" warn />
              <CheckRow l="Khấu hao TSCĐ" v="đã chạy" ok />
              <CheckRow l="Tỉ giá cuối kỳ" v="chờ NHNN" warn />
              <CheckRow l="Trích lập dự phòng" v="—" />
              <button className="bt dark" style={{ justifyContent: "center", marginTop: 4 }}>▶ Chạy quy trình đóng</button>
            </div>
          </div>

          <div className="pn">
            <div className="pn-h"><div className="pn-t">Cân đối thử (TB)</div></div>
            <div className="p4 c gap-3">
              <div className="r aic jcsb">
                <span className="tiny">Tổng Nợ = Tổng Có</span>
                <span className={"chip " + (totals.balanced ? "m" : "p")}>{totals.balanced ? "✓ Cân bằng" : "≈ Cần rà"}</span>
              </div>
              <div className="dnum" style={{ fontSize: 22, color: "var(--t0)" }}>{formatVND(totals.debit)}</div>
              <div className="mb-bar"><div className="mb-fill" style={{ width: totals.balanced ? "100%" : "86%", background: totals.balanced ? "var(--green)" : "var(--amber)" }} /></div>
              <div className="tiny" style={{ color: "var(--t2)" }}>Cập nhật theo dữ liệu đến {formatDate(asOf)}</div>
            </div>
          </div>

          <div className="pn">
            <div className="pn-h"><div className="pn-t">Nhóm tài khoản</div></div>
            <div className="p4 c gap-3">
              {typeTotals.map((group) => (
                <div className="r aic jcsb" key={group.type}>
                  <span style={{ fontSize: 11.5, color: "var(--t1)", fontWeight: 600 }}>{group.type}</span>
                  <span className="mnum" style={{ fontSize: 11, color: "var(--t2)" }}>{group.rows.length} accounts</span>
                </div>
              ))}
            </div>
          </div>

          <div className="hint">
            <span className="ico">ⓘ</span>
            <div>Tip: gõ <b>/jv</b> trong ô tìm để mở tra cứu bút toán theo mã. Bút toán đã post chỉ đảo, không xoá.</div>
          </div>
        </div>
      </div>

      <PostJournalModal open={journalOpen} onClose={() => setJournalOpen(false)} />
      {statementAccount && <AccountStatementPanel account={statementAccount} onClose={() => setStatementAccount(null)} />}
    </>
  );
}

function Kpi({ l, v, sub, tone, up }: { l: string; v: string; sub?: React.ReactNode; tone?: string; up?: boolean }) {
  return (
    <div className={"kpi" + (tone ? " " + tone : "")}>
      <div className="kpi-bar" />
      <div className="kpi-l">{l}</div>
      <div className="kpi-v">{v}</div>
      {sub && <div className="kpi-s"><span className={up ? "kpi-up" : ""}>{sub}</span></div>}
    </div>
  );
}

function JournalRow({ jv, d, m, dr, cr, a, src, st }: { jv: string; d: string; m: string; dr: string; cr: string; a: string; src: string; st: string }) {
  return (
    <tr>
      <td className="ref">{jv}</td>
      <td className="muted mnum">{d}</td>
      <td>{m}</td>
      <td className="ref">{dr}</td>
      <td className="ref">{cr}</td>
      <td className="num" style={{ color: "var(--t0)", fontWeight: 600 }}>{a}</td>
      <td><span className="chip d src-chip">{src}</span></td>
      <td><span className={"chip " + st}>{st === "m" ? "✓ Posted" : st === "p" ? "≈ Partial" : "! Hold"}</span></td>
    </tr>
  );
}

function CheckRow({ l, v, ok, warn }: { l: string; v: string; ok?: boolean; warn?: boolean }) {
  return (
    <div className="r aic gap-2" style={{ padding: "4px 0" }}>
      <span style={{ width: 18, height: 18, borderRadius: "50%", background: ok ? "var(--green)" : warn ? "var(--amber)" : "var(--bg3)", color: "#fff", display: "inline-flex", alignItems: "center", justifyContent: "center", fontSize: 11, fontWeight: 600, flexShrink: 0 }}>
        {ok ? "✓" : warn ? "!" : "·"}
      </span>
      <span style={{ fontSize: 11.5, color: "var(--t1)", fontWeight: 500 }}>{l}</span>
      <span className="mnum" style={{ marginLeft: "auto", fontSize: 11, color: ok ? "var(--green-d)" : warn ? "var(--amber-d)" : "var(--t3)", fontWeight: 600 }}>{v}</span>
    </div>
  );
}

function AccountStatementPanel({ account, onClose }: { account: TrialBalanceRow; onClose: () => void }) {
  const today = new Date().toISOString().slice(0, 10);
  const fromDate = `${today.slice(0, 8)}01`;
  const { data } = useQuery({
    queryKey: ["account-statement", account.code, fromDate, today],
    queryFn: () => ledgerService.getAccountStatement(account.code, fromDate, today),
    retry: 1,
  });
  const rows: StatementRow[] = data?.rows?.length ? data.rows : [
    { entry_date: today, reference: "JE-001", description: "Payment received", debit: 50_000_000, credit: 0, running_balance: account.net_balance },
    { entry_date: today, reference: "JE-002", description: "Bank fee", debit: 0, credit: 650_000, running_balance: account.net_balance - 650_000 },
  ];

  return (
    <div className="fixed inset-0 z-40 bg-black/30" onClick={onClose}>
      <aside className="absolute right-0 top-0 h-full w-[min(720px,94vw)] bg-fin-bg1 border-l border-fin-border shadow-xl grid grid-rows-[60px_1fr]" onClick={(e) => e.stopPropagation()}>
        <header className="px-5 border-b border-fin-border flex items-center gap-2">
          <FileText size={14} className="text-fin-green-md" />
          <div style={{ minWidth: 0 }}>
            <div className="disp text-[18px] text-fin-text0">{account.code} · {account.name}</div>
            <div className="text-[11px] text-fin-text2">Opening balance {formatVND(account.net_balance)}</div>
          </div>
          <Button className="ml-auto" variant="secondary" onClick={onClose}>Đóng</Button>
        </header>
        <div className="p-4 overflow-y-auto">
          <div className="mb-3 bg-fin-green-bg border border-fin-green-md/30 rounded px-3 py-2 text-[11px] text-fin-green-dk">
            Running balance được tính lũy kế theo từng bút toán, màu đỏ khi âm.
          </div>
          <DataTable
            data={rows}
            enableSearch={false}
            enableColumnVisibility={false}
            columns={[
              { accessorKey: "entry_date", header: "Date", cell: ({ row }) => formatDate(row.original.entry_date) },
              { accessorKey: "reference", header: "Ref" },
              { accessorKey: "description", header: "Description" },
              { accessorKey: "debit", header: "DR", cell: ({ row }) => <AmountDisplay amount={row.original.debit} /> },
              { accessorKey: "credit", header: "CR", cell: ({ row }) => <AmountDisplay amount={row.original.credit} /> },
              { accessorKey: "running_balance", header: "Running", cell: ({ row }) => <span className={row.original.running_balance < 0 ? "text-fin-red-md" : "text-fin-green-dk"}><AmountDisplay amount={row.original.running_balance} /></span> },
            ]}
          />
        </div>
      </aside>
    </div>
  );
}

function shortVnd(value: number) {
  const abs = Math.abs(value);
  if (abs >= 1_000_000_000) return `₫ ${(value / 1_000_000_000).toLocaleString("vi-VN", { maximumFractionDigits: 2 })} tỷ`;
  if (abs >= 1_000_000) return `₫ ${(value / 1_000_000).toLocaleString("vi-VN", { maximumFractionDigits: 1 })} tr`;
  return formatVND(value);
}
