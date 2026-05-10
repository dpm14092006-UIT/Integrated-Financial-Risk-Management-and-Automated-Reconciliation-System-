import { create } from "zustand";

export type LiveAlert = {
  id: string;
  level: "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
  message: string;
  createdAt: string;
};

type LiveAlertState = {
  alerts: LiveAlert[];
  pushAlert: (alert: LiveAlert) => void;
  clearAlerts: () => void;
};

export const useLiveAlertStore = create<LiveAlertState>((set) => ({
  alerts: [],
  pushAlert: (alert) => set((state) => ({ alerts: [alert, ...state.alerts] })),
  clearAlerts: () => set({ alerts: [] })
}));
