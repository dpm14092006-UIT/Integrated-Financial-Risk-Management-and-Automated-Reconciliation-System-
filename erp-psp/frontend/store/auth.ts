"use client";

import axios from "axios";
import { create } from "zustand";

import { Role } from "../lib/auth";

export interface AuthUser {
  id: string;
  email: string;
  role: Role;
}

interface AuthState {
  user: AuthUser | null;
  isLoading: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  checkAuth: () => Promise<void>;
}

const authApi = axios.create({ baseURL: "" });

function extractErrorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const message = error.response?.data?.message;
    if (typeof message === "string" && message.trim()) {
      return message;
    }
    if (error.response?.status === 401) {
      return "Email hoặc mật khẩu không đúng";
    }
    if (error.response?.status && error.response.status >= 500) {
      return "Dịch vụ đăng nhập tạm thời không khả dụng";
    }
  }
  return "Không thể đăng nhập lúc này";
}

export const useAuthStore = create<AuthState>((set) => ({
  user: null,
  isLoading: false,
  login: async (email: string, password: string) => {
    set({ isLoading: true });
    try {
      await authApi.post("/api/auth/login", { email, password });
      const response = await authApi.get("/api/auth/me");
      set({ user: response.data?.user ?? null, isLoading: false });
    } catch (error) {
      set({ user: null, isLoading: false });
      throw new Error(extractErrorMessage(error));
    }
  },
  logout: async () => {
    set({ isLoading: true });
    await authApi.post("/api/auth/logout");
    set({ user: null, isLoading: false });
  },
  checkAuth: async () => {
    set({ isLoading: true });
    try {
      const response = await authApi.get("/api/auth/me");
      set({ user: response.data?.user ?? null, isLoading: false });
    } catch {
      set({ user: null, isLoading: false });
    }
  },
}));
