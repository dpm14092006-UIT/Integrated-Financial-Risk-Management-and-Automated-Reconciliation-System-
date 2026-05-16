"use client";

import React from "react";
import { QueryClientProvider } from "@tanstack/react-query";
import { Toaster } from "sonner";

import { queryClient } from "../lib/api-client";
import { LanguageProvider } from "../lib/i18n";
import { useEventStream } from "../hooks/useEventStream";
import { useAuthStore } from "../store/auth";

export default function Providers({ children }: { children: React.ReactNode }) {
  useEventStream();
  const checkAuth = useAuthStore((s) => s.checkAuth);
  React.useEffect(() => {
    checkAuth().catch(() => undefined);
  }, [checkAuth]);
  return (
    <QueryClientProvider client={queryClient}>
      <LanguageProvider>
        {children}
        <Toaster richColors position="top-right" />
      </LanguageProvider>
    </QueryClientProvider>
  );
}
