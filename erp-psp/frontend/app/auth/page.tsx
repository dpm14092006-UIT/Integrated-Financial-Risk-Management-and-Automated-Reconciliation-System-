"use client";

import { useState } from "react";
import type { ReactNode } from "react";
import { useRouter } from "next/navigation";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";

import { LanguageToggle } from "../../components/layout/LanguageToggle";
import { useAuthStore } from "../../store/auth";

const schema = z.object({
  email: z.string().email({ message: "Email không hợp lệ" }),
  password: z.string().min(1, { message: "Vui lòng nhập mật khẩu" }),
});

type LoginForm = z.infer<typeof schema>;

export default function LoginPage() {
  const router = useRouter();
  const login = useAuthStore((state) => state.login);
  const [roleHint, setRoleHint] = useState<"FINANCE" | "CFO">("FINANCE");

  const {
    register,
    handleSubmit,
    setValue,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<LoginForm>({
    resolver: zodResolver(schema),
    defaultValues: { email: "finance@psp.vn", password: "finance@psp.vn" },
  });

  const selectRole = (role: "FINANCE" | "CFO") => {
    setRoleHint(role);
    const email = role === "FINANCE" ? "finance@psp.vn" : "cfo@psp.vn";
    setValue("email", email, { shouldValidate: true });
    setValue("password", email, { shouldValidate: true });
  };

  const onSubmit = async (values: LoginForm) => {
    try {
      await login(values.email, values.password);
      const role = useAuthStore.getState().user?.role;
      router.push(role === "CFO" ? "/executive/overview" : "/finance/reconciliation/dashboard");
    } catch (error) {
      const message = error instanceof Error ? error.message : "Không thể đăng nhập lúc này";
      setError("root", { message });
    }
  };

  return (
    <div className="scr dk" style={{ display: "grid", gridTemplateColumns: "520px 1fr", height: "100vh" }}>
      <div style={{ position: "fixed", right: 24, top: 20, zIndex: 20 }}>
        <LanguageToggle theme="auth" />
      </div>
      <div
        style={{
          background: "var(--dk1)",
          borderRight: "1px solid var(--dk-border)",
          padding: "48px 56px",
          display: "flex",
          flexDirection: "column",
          justifyContent: "center",
        }}
      >
        <div className="brand" style={{ fontSize: 18 }}>
          <div className="brand-mark" style={{ width: 28, height: 28, fontSize: 12 }}>Đ</div>
          <span>ĐỐI SOÁT</span>
        </div>
        <div
          style={{
            marginTop: 8,
            fontSize: 11,
            color: "var(--dk-text2)",
            letterSpacing: ".06em",
            textTransform: "uppercase",
          }}
        >
          Hệ thống đối soát giao dịch · v3.4.1
        </div>

        <div style={{ marginTop: 32, maxWidth: 340 }}>
          <div
            style={{
              fontFamily: "var(--display)",
              fontSize: 24,
              fontWeight: 600,
              color: "var(--dk-text0)",
              lineHeight: 1.15,
            }}
          >
            Đăng nhập
          </div>
          <div style={{ fontSize: 11, color: "var(--dk-text2)", marginTop: 6, marginBottom: 24 }}>
            Chọn workspace, nhập tài khoản nội bộ.
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 6, marginBottom: 18 }}>
            <RoleChip
              label="Kế toán"
              desc="finance@psp.vn"
              active={roleHint === "FINANCE"}
              onClick={() => selectRole("FINANCE")}
            />
            <RoleChip
              label="CFO"
              desc="cfo@psp.vn"
              active={roleHint === "CFO"}
              onClick={() => selectRole("CFO")}
            />
          </div>

          <form onSubmit={handleSubmit(onSubmit)}>
            <DKField label="Email công ty">
              <input
                type="email"
                {...register("email")}
                style={{
                  width: "100%",
                  background: "var(--dk2)",
                  border: "1px solid var(--dk-border2)",
                  borderRadius: 3,
                  padding: "9px 12px",
                  fontFamily: "var(--mono)",
                  fontSize: 12,
                  color: "var(--dk-text0)",
                  outline: "none",
                }}
              />
              {errors.email && <div style={{ fontSize: 10, color: "#ff6b6b", marginTop: 4 }}>{errors.email.message}</div>}
            </DKField>

            <div style={{ height: 12 }} />

            <DKField label="Mật khẩu">
              <input
                type="password"
                {...register("password")}
                style={{
                  width: "100%",
                  background: "var(--dk2)",
                  border: "1px solid var(--dk-border2)",
                  borderRadius: 3,
                  padding: "9px 12px",
                  fontFamily: "var(--mono)",
                  fontSize: 12,
                  color: "var(--dk-text0)",
                  outline: "none",
                }}
              />
              {errors.password && (
                <div style={{ fontSize: 10, color: "#ff6b6b", marginTop: 4 }}>{errors.password.message}</div>
              )}
            </DKField>

            {errors.root && (
              <div
                style={{
                  marginTop: 12,
                  padding: "8px 12px",
                  background: "rgba(255,74,74,.12)",
                  border: "1px solid rgba(255,74,74,.3)",
                  borderRadius: 3,
                  fontSize: 11,
                  color: "#ff9090",
                }}
              >
                {errors.root.message}
              </div>
            )}

            <button
              type="submit"
              disabled={isSubmitting}
              style={{
                width: "100%",
                marginTop: 18,
                padding: "11px 12px",
                background: "#1e90ff",
                border: "none",
                borderRadius: 3,
                fontFamily: "var(--display)",
                fontSize: 13,
                fontWeight: 600,
                letterSpacing: ".04em",
                color: "#08111d",
                cursor: isSubmitting ? "not-allowed" : "pointer",
                opacity: isSubmitting ? 0.7 : 1,
              }}
            >
              {isSubmitting ? "Đang xử lý..." : "ĐĂNG NHẬP"}
            </button>
          </form>
        </div>
      </div>

      <div
        style={{
          background: "var(--dk0)",
          padding: "48px 56px",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
        }}
      >
        <div>
          <div className="tiny" style={{ color: "var(--dk-text2)" }}>HÔM NAY</div>
          <div
            style={{
              fontFamily: "var(--display)",
              fontSize: 34,
              fontWeight: 600,
              color: "var(--dk-text0)",
              lineHeight: 1.1,
              marginTop: 12,
              maxWidth: 520,
            }}
          >
            Khớp <span style={{ color: "var(--dk-teal)" }}>96.5%</span> giao dịch tự động.
          </div>
          <div style={{ fontSize: 12, color: "var(--dk-text1)", marginTop: 14, lineHeight: 1.7, maxWidth: 480 }}>
            Sao kê VCB, CTB, Binance được đối chiếu với sổ nội bộ qua 12 luật khớp và ML tolerance.
          </div>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(3,1fr)", gap: 10, marginTop: 32 }}>
          <MetricCard label="MATCHED" value="847" sub="+11 / hôm qua" color="var(--dk-teal)" />
          <MetricCard label="PARTIAL" value="23" sub="±0.5% tolerance" color="#f5a623" />
          <MetricCard label="UNMATCHED" value="7" sub="manual queue" color="#ff4a4a" />
        </div>
      </div>
    </div>
  );
}

function RoleChip({
  label,
  desc,
  active,
  onClick,
}: {
  label: string;
  desc: string;
  active: boolean;
  onClick: () => void;
}) {
  return (
    <div
      onClick={onClick}
      style={{
        padding: "9px 12px",
        border: "1px solid " + (active ? "var(--dk-blue-d)" : "var(--dk-border2)"),
        background: active ? "rgba(30,144,255,.12)" : "transparent",
        color: active ? "var(--dk-blue)" : "var(--dk-text1)",
        borderRadius: 3,
        cursor: "pointer",
      }}
    >
      <div style={{ fontSize: 11, fontWeight: 600 }}>{label}</div>
      <div style={{ fontSize: 9.5, opacity: 0.85, marginTop: 1 }}>{desc}</div>
    </div>
  );
}

function DKField({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <div
        style={{
          fontSize: 9.5,
          color: "var(--dk-text1)",
          letterSpacing: ".1em",
          textTransform: "uppercase",
          marginBottom: 6,
          fontWeight: 500,
        }}
      >
        {label}
      </div>
      {children}
    </div>
  );
}

function MetricCard({
  label,
  value,
  sub,
  color,
}: {
  label: string;
  value: string;
  sub: string;
  color: string;
}) {
  return (
    <div style={{ background: "var(--dk1)", border: "1px solid var(--dk-border)", borderRadius: 4, padding: "14px 16px" }}>
      <div className="tiny" style={{ color: "var(--dk-text2)" }}>{label}</div>
      <div style={{ fontFamily: "var(--display)", fontSize: 28, fontWeight: 600, color, marginTop: 6 }}>{value}</div>
      <div style={{ fontSize: 9.5, color: "var(--dk-text2)", marginTop: 6 }}>{sub}</div>
    </div>
  );
}
