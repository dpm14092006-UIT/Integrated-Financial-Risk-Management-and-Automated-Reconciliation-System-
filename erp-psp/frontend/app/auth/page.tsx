"use client";

import { Loader2, Lock } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";

import { useAuthStore } from "../../store/auth";
import { cn } from "../../lib/cn";

const schema = z.object({
  email: z.string().email({ message: "Email không hợp lệ" }),
  password: z.string().min(1, { message: "Vui lòng nhập mật khẩu" }),
});

type LoginForm = z.infer<typeof schema>;
type RoleHint = "FINANCE" | "CFO";

export default function LoginPage() {
  const router = useRouter();
  const login = useAuthStore((s) => s.login);
  const [roleHint, setRoleHint] = useState<RoleHint>("FINANCE");
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<LoginForm>({
    resolver: zodResolver(schema),
    defaultValues: { email: "finance@psp.vn", password: "" },
  });

  const onSubmit = async (values: LoginForm) => {
    try {
      await login(values.email, values.password);
      const role = useAuthStore.getState().user?.role;
      router.push(role === "FINANCE" || role === "ADMIN" ? "/finance/reconciliation" : "/executive/overview");
    } catch {
      setError("root", { message: "Email hoặc mật khẩu không đúng" });
    }
  };

  const accent = roleHint === "FINANCE" ? "#0F6E56" : "#1e90ff";

  return (
    <div className="grid grid-cols-1 md:grid-cols-2 min-h-screen">
      {/* LEFT — login (dark) */}
      <div className="relative bg-cfo-bg0 flex flex-col items-center justify-center px-8 py-10 border-r border-cfo-border overflow-hidden">
        {/* grid background */}
        <svg
          className="absolute inset-0 w-full h-full opacity-[0.04] pointer-events-none"
          xmlns="http://www.w3.org/2000/svg"
        >
          <defs>
            <pattern id="grid-bg" width="30" height="30" patternUnits="userSpaceOnUse">
              <path d="M 30 0 L 0 0 0 30" fill="none" stroke="#1e90ff" strokeWidth="0.5" />
            </pattern>
          </defs>
          <rect width="100%" height="100%" fill="url(#grid-bg)" />
        </svg>

        <div className="relative z-10 w-full max-w-[300px] flex flex-col items-center">
          <div className="flex items-center gap-2.5 mb-2 font-display text-[20px] font-bold text-cfo-text0">
            <span className="w-2.5 h-2.5 rounded-full bg-cfo-blue" />
            SENTINEL ERP
          </div>
          <div className="text-[11px] text-cfo-text2 mb-9 text-center tracking-widest2">
            PSP · Anti-Money Laundering · Auto-Reconciliation
          </div>

          <form onSubmit={handleSubmit(onSubmit)} className="w-full">
            <div className="font-display text-[18px] font-medium text-cfo-text0 mb-1">Đăng nhập</div>
            <div className="text-[11px] text-cfo-text2 mb-6">
              Chọn vai trò và nhập thông tin xác thực
            </div>

            <div className="grid grid-cols-2 gap-1.5 mb-5">
              <RoleChip
                role="FINANCE"
                active={roleHint === "FINANCE"}
                label="Kế toán"
                desc="Finance workspace"
                onClick={() => setRoleHint("FINANCE")}
              />
              <RoleChip
                role="CFO"
                active={roleHint === "CFO"}
                label="CFO"
                desc="Executive dashboard"
                onClick={() => setRoleHint("CFO")}
              />
            </div>

            <Field label="EMAIL">
              <input
                type="email"
                placeholder="user@psp.vn"
                {...register("email")}
                className="w-full bg-cfo-bg1 border border-cfo-border2 rounded-sm px-3 py-2 font-mono text-[12px] text-cfo-text0 outline-none focus:border-cfo-blue placeholder:text-cfo-text2"
              />
              {errors.email && <span className="error">{errors.email.message}</span>}
            </Field>

            <Field label="MẬT KHẨU">
              <input
                type="password"
                placeholder="••••••••"
                {...register("password")}
                className="w-full bg-cfo-bg1 border border-cfo-border2 rounded-sm px-3 py-2 font-mono text-[12px] text-cfo-text0 outline-none focus:border-cfo-blue placeholder:text-cfo-text2"
              />
              {errors.password && <span className="error">{errors.password.message}</span>}
            </Field>

            {errors.root && <div className="error-banner mb-3">{errors.root.message}</div>}

            <button
              type="submit"
              disabled={isSubmitting}
              style={{ backgroundColor: accent }}
              className="w-full py-2.5 border-0 rounded-sm font-display text-[13px] font-medium text-cfo-bg0 cursor-pointer tracking-wide hover:brightness-110 transition mb-3 inline-flex items-center justify-center gap-2 disabled:opacity-60"
            >
              {isSubmitting && <Loader2 size={14} className="animate-spin" />}
              {isSubmitting ? "Đang xử lý..." : "Đăng nhập →"}
            </button>

            <div className="text-[10px] text-cfo-text2 text-center flex items-center justify-center gap-1.5">
              <Lock size={11} />
              JWT · httpOnly cookie · RBAC
            </div>
          </form>
        </div>

        <div className="absolute bottom-5 left-0 right-0 flex justify-center gap-3 text-[10px] text-cfo-text2">
          <StatusDot label="DuckDB online" />
          <StatusDot label="BentoML online" />
          <StatusDot label="Redis connected" />
        </div>
      </div>

      {/* RIGHT — preview / system info (light) */}
      <div className="bg-[#f0f3f7] flex flex-col items-center justify-center p-6">
        <div className="text-[11px] text-fin-text2 mb-3 text-center tracking-widest2">
          AUTO-RECONCILIATION · AML · LIQUIDITY · STR
        </div>
        <div className="bg-white border border-fin-border rounded-md w-full max-w-[360px] overflow-hidden shadow-[0_4px_20px_rgba(0,0,0,0.08)]">
          <div className="px-4 py-3.5 border-b border-fin-border flex items-center gap-2">
            <span
              className={cn(
                "w-2 h-2 rounded-full",
                roleHint === "FINANCE" ? "bg-fin-green-md" : "bg-fin-blue-md"
              )}
            />
            <div className="font-display text-[13px] font-medium text-fin-text0">
              {roleHint === "FINANCE" ? "Finance workspace" : "Executive dashboard"}
            </div>
          </div>
          <div className="p-4">
            <ul className="space-y-2 text-[11px] text-fin-text1">
              {(roleHint === "FINANCE"
                ? [
                    "Worklist khớp giao dịch tự động ngân hàng",
                    "Hạch toán bút toán đề xuất 1-click",
                    "Trial balance · Account statement realtime",
                    "Import CSV VCB / Citibank / Binance",
                  ]
                : [
                    "Liquidity 24h SSE realtime",
                    "AI Sentinel — TabNet XAI risk scoring",
                    "STR report generator — 4 phần A/B/C/D",
                    "AML model monitoring · drift detection",
                  ]
              ).map((line) => (
                <li key={line} className="flex items-start gap-2">
                  <span className="text-fin-green-md mt-0.5">✓</span>
                  <span>{line}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
        <div className="mt-3 text-[10px] text-fin-text3">
          v0.1.0 · Build {new Date().toISOString().slice(0, 10)}
        </div>
      </div>
    </div>
  );
}

function RoleChip({
  role,
  active,
  label,
  desc,
  onClick,
}: {
  role: RoleHint;
  active: boolean;
  label: string;
  desc: string;
  onClick: () => void;
}) {
  const activeCls =
    role === "FINANCE"
      ? "border-cfo-teal-dim bg-cfo-teal-dim text-cfo-teal"
      : "border-cfo-blue-dim bg-cfo-blue-dim text-cfo-blue";
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "px-2.5 py-2 border rounded-sm cursor-pointer text-center transition-all",
        active
          ? activeCls
          : "border-cfo-border2 text-cfo-text1 hover:border-cfo-blue-dim hover:bg-cfo-bg2"
      )}
    >
      <div className="text-[11px] font-medium">{label}</div>
      <div className="text-[9px] mt-0.5 opacity-80">{desc}</div>
    </button>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block mb-3.5">
      <div className="text-[10px] text-cfo-text1 tracking-widest2 mb-1.5">{label}</div>
      {children}
    </label>
  );
}

function StatusDot({ label }: { label: string }) {
  return (
    <span className="inline-flex items-center">
      <span className="w-1.5 h-1.5 rounded-full bg-cfo-teal mr-1" />
      {label}
    </span>
  );
}
