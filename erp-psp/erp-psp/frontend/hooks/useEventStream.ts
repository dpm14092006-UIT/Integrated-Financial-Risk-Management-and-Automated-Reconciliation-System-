"use client";

import { useEffect } from "react";
import { toast } from "sonner";

import { formatVND } from "../lib/formatters";
import { useNotificationStore } from "../store/notifications";
import { JournalPostedEvent, ReconciliationEvent, RiskAlertEvent, useRealtimeStore } from "../store/realtime";

export function useEventStream() {
  const addNotification = useNotificationStore((s) => s.add);
  const updateRealtime = useRealtimeStore((s) => s.update);
  const pushRiskAlert = useRealtimeStore((s) => s.pushRiskAlert);
  const applyReconciliationEvent = useRealtimeStore((s) => s.applyReconciliationEvent);
  const applyJournalEvent = useRealtimeStore((s) => s.applyJournalEvent);
  const setSseConnected = useRealtimeStore((s) => s.setSseConnected);

  useEffect(() => {
    let isClosed = false;
    let retryTimer: number | undefined;
    let es: EventSource | undefined;
    let retryDelay = 5000;

    if (typeof window !== "undefined" && window.localStorage.getItem("sentinel:disable-sse") === "1") {
      setSseConnected(false);
      return;
    }

    const connect = () => {
      if (document.visibilityState === "hidden") return;
      es = new EventSource("/api/events/stream", { withCredentials: true });
      es.onopen = () => {
        retryDelay = 5000;
        setSseConnected(true);
      };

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

      es.onerror = () => {
        setSseConnected(false);
        es?.close();
        if (!isClosed) {
          retryTimer = window.setTimeout(connect, retryDelay);
          retryDelay = Math.min(retryDelay * 2, 60000);
        }
      };
    };

    connect();
    const onVisibilityChange = () => {
      if (document.visibilityState === "visible" && !isClosed && (!es || es.readyState === EventSource.CLOSED)) {
        connect();
      }
    };
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => {
      isClosed = true;
      setSseConnected(false);
      document.removeEventListener("visibilitychange", onVisibilityChange);
      es?.close();
      if (retryTimer) {
        window.clearTimeout(retryTimer);
      }
    };
  }, [addNotification, updateRealtime, pushRiskAlert, applyReconciliationEvent, applyJournalEvent, setSseConnected]);
}
