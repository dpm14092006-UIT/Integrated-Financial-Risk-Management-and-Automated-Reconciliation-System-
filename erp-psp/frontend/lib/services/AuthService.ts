"use client";

import { ApiClient } from "./ApiClient";

export type UserRole = "ADMIN" | "FINANCE" | "CFO";

export interface AuthUser {
  id: string;
  email: string;
  role: UserRole;
}

export class AuthService extends ApiClient {
  async login(email: string, password: string): Promise<{ user: AuthUser | null }> {
    await this.post("/api/auth/login", { email, password });
    return this.me();
  }

  async logout(): Promise<void> {
    await this.post("/api/auth/logout");
  }

  async me(): Promise<{ user: AuthUser | null }> {
    return this.get<{ user: AuthUser | null }>("/api/auth/me");
  }
}
