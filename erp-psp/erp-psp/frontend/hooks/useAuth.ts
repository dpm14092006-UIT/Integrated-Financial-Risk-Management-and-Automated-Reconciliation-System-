"use client";

import { useEffect } from "react";

import { useAuthStore } from "../store/auth";

export function useAuth() {
  const { user, isLoading, login, logout, checkAuth } = useAuthStore();

  useEffect(() => {
    checkAuth().catch(() => undefined);
  }, [checkAuth]);

  return { user, isLoading, login, logout };
}