"use client";

import { Bell } from "lucide-react";

import { useNotifications } from "../../hooks/useNotifications";

export default function NotificationBell() {
  const { unread, markAllRead } = useNotifications();

  return (
    <button type="button" className="notif-bell" onClick={markAllRead}>
      <Bell size={18} />
      {unread > 0 && <span className="notif-count">{unread}</span>}
    </button>
  );
}