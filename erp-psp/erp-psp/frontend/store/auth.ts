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

export const useAuthStore = create<AuthState>((set) => ({
  user: null,
  isLoading: false,
  login: async (email: string, password: string) => {
    set({ isLoading: true });
    try {
      await authApi.post("/api/auth/login", { email, password });
      const response = await authApi.get("/api/auth/me");
      set({ user: response.data?.user ?? null, isLoading: false });
    } catch {
      set({ user: null, isLoading: false });
      throw new Error("Email hoặc mật khẩu không đúng");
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
