"use client";

import { create } from "zustand";

export interface NotificationItem {
  id: string;
  title: string;
  message: string;
  level: "info" | "warning" | "error";
  createdAt: string;
  read?: boolean;
}

interface NotificationState {
  items: NotificationItem[];
  unread: number;
  add: (item: NotificationItem) => void;
  markAllRead: () => void;
}

export const useNotificationStore = create<NotificationState>((set) => ({
  items: [],
  unread: 0,
  add: (item) =>
    set((state) => ({
      items: [item, ...state.items],
      unread: state.unread + (item.read ? 0 : 1),
    })),
  markAllRead: () =>
    set((state) => ({
      items: state.items.map((item) => ({ ...item, read: true })),
      unread: 0,
    })),
}));