"use client";

import { useRealtimeStore } from "../../store/realtime";

/**
 * Lightweight visual indicator. Subscribes to the same SSE endpoint just to
 * surface connection state — payload events are handled by `useEventStream`
 * inside Providers.
 */
export function SseIndicator() {
  const connected = useRealtimeStore((s) => s.sseConnected);

  return (
    <div className="flex items-center gap-1.5 text-[10px] text-cfo-teal">
      <span
        className={`w-1.5 h-1.5 rounded-full bg-cfo-teal ${
          connected ? "animate-pulse-soft" : "opacity-40"
        }`}
      />
      <span>{connected ? "SSE CONNECTED" : "SSE OFFLINE"}</span>
    </div>
  );
}
