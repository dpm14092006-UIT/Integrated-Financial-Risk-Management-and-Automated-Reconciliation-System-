"use client";

import axios, { AxiosError, type AxiosInstance, type AxiosRequestConfig } from "axios";
import { toast } from "sonner";

let redirectingToAuth = false;

export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(message: string, status: number, detail?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export class ApiClient {
  protected http: AxiosInstance;

  constructor(baseURL = "") {
    this.http = axios.create({ baseURL });
    this.http.interceptors.response.use(
      (res) => res,
      (err: AxiosError<{ detail?: string }>) => {
        const status = err.response?.status ?? 0;
        const detail = err.response?.data?.detail ?? err.message;

        if (status === 401) {
          toast.error("Phiên đăng nhập đã hết hạn");
          if (typeof window !== "undefined" && !redirectingToAuth && window.location.pathname !== "/auth") {
            redirectingToAuth = true;
            window.location.assign("/auth");
          }
        } else if (status === 403) {
          toast.error("Không có quyền truy cập");
        } else if (status >= 500) {
          toast.error("Lỗi máy chủ, vui lòng thử lại");
        }

        return Promise.reject(new ApiError(String(detail), status, err.response?.data));
      }
    );
  }

  protected async get<T>(url: string, config?: AxiosRequestConfig): Promise<T> {
    const res = await this.http.get<T>(url, config);
    return res.data;
  }

  protected async post<T>(url: string, body?: unknown, config?: AxiosRequestConfig): Promise<T> {
    const res = await this.http.post<T>(url, body, config);
    return res.data;
  }

  protected async patch<T>(url: string, body?: unknown, config?: AxiosRequestConfig): Promise<T> {
    const res = await this.http.patch<T>(url, body, config);
    return res.data;
  }

  protected async put<T>(url: string, body?: unknown, config?: AxiosRequestConfig): Promise<T> {
    const res = await this.http.put<T>(url, body, config);
    return res.data;
  }

  protected async delete<T>(url: string, config?: AxiosRequestConfig): Promise<T> {
    const res = await this.http.delete<T>(url, config);
    return res.data;
  }
}
