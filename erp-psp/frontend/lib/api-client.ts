"use client";

// Legacy shim - kept for hooks/stores that imported `api`/`queryClient` directly.
// New code should import from `lib/services` instead.

import axios from "axios";
import { toast } from "sonner";

export { queryClient } from "./services";

const api = axios.create({ baseURL: "" });

api.interceptors.response.use(
  (res) => res,
  (err) => {
    const status = err?.response?.status;
    if (status === 403) {
      toast.error("Không có quyền truy cập");
    }
    return Promise.reject(err);
  }
);

export default api;
