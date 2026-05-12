"use client";

import { useNotificationStore } from "../store/notifications";

export function useNotifications() {
  return useNotificationStore();
}