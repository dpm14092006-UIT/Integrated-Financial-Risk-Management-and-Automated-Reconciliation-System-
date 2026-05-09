"use client";

import { Lock, LockOpen, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { Button } from "../ui/Button";
import { ledgerService } from "../../lib/services";
import type { FiscalPeriod } from "../../lib/services/LedgerService";

const STATUS_STYLE: Record<string, string> = {
  OPEN:   "bg-fin-green-bg border-fin-green-md/40 text-fin-green-dk",
  LOCKED: "bg-fin-red-bg border-fin-red-md/40 text-fin-red-dk",
  CLOSED: "bg-fin-bg0 border-fin-border text-fin-text3",
};

export function FiscalPeriodPanel() {
  const [periods, setPeriods] = useState<FiscalPeriod[]>([]);
  const [loading, setLoading] = useState(true);
  const [unlockReason, setUnlockReason] = useState<Record<string, string>>({});
  const [unlocking, setUnlocking] = useState<string | null>(null);
  const [locking, setLocking] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await ledgerService.listFiscalPeriods();
      setPeriods(data);
    } catch {
      toast.error("Không tải được danh sách fiscal periods");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const handleLock = async (periodName: string) => {
    setLocking(periodName);
    try {
      const res = await ledgerService.lockFiscalPeriod(periodName);
      toast.success(res.detail ?? `Đã lock kỳ ${periodName}`);
      load();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Không thể lock");
    } finally {
      setLocking(null);
    }
  };

  const handleUnlock = async (periodName: string) => {
    const reason = unlockReason[periodName] ?? "";
    if (reason.length < 5) {
      toast.error("Nhập lý do mở khoá (tối thiểu 5 ký tự)");
      return;
    }
    setUnlocking(periodName);
    try {
      const res = await ledgerService.unlockFiscalPeriod(periodName, reason);
      toast.success(res.detail ?? `Đã unlock kỳ ${periodName}`);
      setUnlockReason((prev) => ({ ...prev, [periodName]: "" }));
      load();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Không thể unlock");
    } finally {
      setUnlocking(null);
    }
  };

  if (loading) {
    return <div className="text-[12px] text-fin-text2 p-4">Đang tải...</div>;
  }

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between mb-3">
        <span className="text-[11px] text-fin-text2">{periods.length} kỳ kế toán</span>
        <button onClick={load} className="text-fin-text3 hover:text-fin-text1">
          <RefreshCw size={12} />
        </button>
      </div>

      {periods.map((period) => {
        const isLocked = period.status === "LOCKED";
        const isOpen   = period.status === "OPEN";

        return (
          <div key={period.id} className="border border-fin-border rounded bg-fin-bg2 px-3 py-2.5 space-y-2">
            <div className="flex items-center gap-3">
              {isLocked ? <Lock size={12} className="text-fin-red-dk shrink-0" /> : <LockOpen size={12} className="text-fin-green-dk shrink-0" />}

              <div className="flex-1">
                <div className="flex items-center gap-2">
                  <span className="text-[12px] font-medium text-fin-text0">{period.period_name}</span>
                  <span className={`text-[9px] px-1.5 py-0.5 rounded border font-medium ${STATUS_STYLE[period.status] ?? STATUS_STYLE.CLOSED}`}>
                    {period.status}
                  </span>
                </div>
                <div className="text-[10px] text-fin-text2">
                  {period.start_date} → {period.end_date}
                  {isLocked && period.locked_by && (
                    <span className="ml-2 text-fin-text3">· locked by {period.locked_by}</span>
                  )}
                </div>
              </div>

              <div className="flex gap-1 shrink-0">
                {isOpen && (
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => handleLock(period.period_name)}
                    disabled={locking === period.period_name}
                  >
                    <Lock size={11} />
                    {locking === period.period_name ? "..." : "Lock"}
                  </Button>
                )}
                {isLocked && (
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => handleUnlock(period.period_name)}
                    disabled={unlocking === period.period_name}
                    className="border-fin-red-md/40 text-fin-red-dk hover:bg-fin-red-bg"
                  >
                    <LockOpen size={11} />
                    {unlocking === period.period_name ? "..." : "Unlock"}
                  </Button>
                )}
              </div>
            </div>

            {/* Unlock reason input */}
            {isLocked && (
              <input
                value={unlockReason[period.period_name] ?? ""}
                onChange={(e) => setUnlockReason((prev) => ({ ...prev, [period.period_name]: e.target.value }))}
                className="journal-input w-full text-[10px]"
                placeholder="Lý do mở khoá (bắt buộc)..."
              />
            )}
          </div>
        );
      })}
    </div>
  );
}
