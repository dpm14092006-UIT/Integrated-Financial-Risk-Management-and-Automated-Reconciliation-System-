"use client";

import { useEffect } from "react";
import { toast } from "sonner";
import { usePathname } from "next/navigation";

import { formatVND } from "../lib/formatters";
import { useNotificationStore } from "../store/notifications";
import { useAuthStore } from "../store/auth";
import { JournalPostedEvent, ReconciliationEvent, RiskAlertEvent, TransactionImportEvent, useRealtimeStore } from "../store/realtime";

export function useEventStream() {
  const pathname = usePathname();
  const user = useAuthStore((s) => s.user);
  const addNotification = useNotificationStore((s) => s.add);
  const updateRealtime = useRealtimeStore((s) => s.update);
  const pushRiskAlert = useRealtimeStore((s) => s.pushRiskAlert);
  const applyReconciliationEvent = useRealtimeStore((s) => s.applyReconciliationEvent);
  const applyJournalEvent = useRealtimeStore((s) => s.applyJournalEvent);
  const applyTransactionImportEvent = useRealtimeStore((s) => s.applyTransactionImportEvent);
  const setSseConnected = useRealtimeStore((s) => s.setSseConnected);

  useEffect(() => {
    const shouldConnect =
      Boolean(user) &&
      pathname !== "/auth" &&
      (pathname.startsWith("/finance/reconciliation") || pathname.startsWith("/executive"));

    if (!shouldConnect) {
      setSseConnected(false);
      return;
    }

    let isClosed = false;
    let retryTimer: number | undefined;
    let es: EventSource | undefined;

    const connect = () => {
      es = new EventSource("/api/events/stream", { withCredentials: true });
      es.onopen = () => setSseConnected(true);

      es.addEventListener("risk.alert", (event) => {
        const payload = JSON.parse((event as MessageEvent).data) as RiskAlertEvent;
        pushRiskAlert(payload);
        addNotification({
          id: payload.event_id ?? payload.transaction_id,
          title: `Risk ${payload.risk_level}`,
          message: `Transaction ${payload.transaction_id.slice(-8)} - ${formatVND(payload.amount)}`,
          level: payload.risk_level === "CRITICAL" ? "error" : "warning",
          createdAt: payload.timestamp,
        });
        if (payload.risk_level === "HIGH" || payload.risk_level === "CRITICAL") {
          toast.error(`Risk ${payload.risk_level}: ${formatVND(payload.amount)}`);
        }
      });

      es.addEventListener("recon.completed", (event) => {
        const payload = JSON.parse((event as MessageEvent).data) as ReconciliationEvent;
        updateRealtime("reconciliation", payload);
        applyReconciliationEvent(payload);
        toast.info(`Reconciliation done: ${payload.matched} matched, ${payload.unmatched} unmatched`);
      });

      es.addEventListener("ledger.posted", (event) => {
        const payload = JSON.parse((event as MessageEvent).data) as JournalPostedEvent;
        updateRealtime("journal", payload);
        applyJournalEvent(payload);
      });

      es.addEventListener("transaction.import", (event) => {
        const payload = JSON.parse((event as MessageEvent).data) as TransactionImportEvent;
        updateRealtime("transactionImport", payload);
        applyTransactionImportEvent(payload);
        if (payload.status === "COMPLETED") {
          toast.success(`Import hoàn tất: ${payload.imported.toLocaleString("vi-VN")} giao dịch`);
        } else if (payload.status === "RUNNING" && payload.imported > 0) {
          toast.info(`Import đang chạy: ${payload.imported.toLocaleString("vi-VN")}/${payload.parquet_rows.toLocaleString("vi-VN")} giao dịch`);
        }
      });

      es.onerror = () => {
        setSseConnected(false);
        es?.close();
        if (!isClosed) {
          retryTimer = window.setTimeout(connect, 15000);
        }
      };
    };

    connect();
    return () => {
      isClosed = true;
      setSseConnected(false);
      es?.close();
      if (retryTimer) {
        window.clearTimeout(retryTimer);
      }
    };
  }, [addNotification, updateRealtime, pushRiskAlert, applyReconciliationEvent, applyJournalEvent, applyTransactionImportEvent, pathname, setSseConnected, user]);
}
