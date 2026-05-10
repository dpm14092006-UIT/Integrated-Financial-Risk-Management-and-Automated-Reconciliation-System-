import { create } from "zustand";

export type MatchRecord = {
  id: string;
  status: string;
  amount: number;
  currency: string;
};

type ReconciliationState = {
  matches: MatchRecord[];
  setMatches: (matches: MatchRecord[]) => void;
};

export const useReconciliationStore = create<ReconciliationState>((set) => ({
  matches: [],
  setMatches: (matches) => set({ matches })
}));
