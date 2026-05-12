export type Role = "ADMIN" | "FINANCE" | "CFO" | "VIEWER";

export interface DecodedToken {
  sub: string;
  email?: string;
  role?: Role;
  exp?: number;
}

export function decodeJwt(token: string): DecodedToken | null {
  try {
    const payload = token.split(".")[1];
    if (!payload) return null;
    const json = atob(payload.replace(/-/g, "+").replace(/_/g, "/"));
    return JSON.parse(json) as DecodedToken;
  } catch {
    return null;
  }
}