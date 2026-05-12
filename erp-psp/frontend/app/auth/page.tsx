"use client";

import { useState, useEffect } from "react";
import { useRouter } from "next/navigation";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";

import { useAuthStore } from "../../store/auth";

const schema = z.object({
  email: z.string().email({ message: "Email không hợp lệ" }),
  password: z.string().min(1, { message: "Vui lòng nhập mật khẩu" }),
});

type LoginForm = z.infer<typeof schema>;

export default function LoginPage() {
  const router = useRouter();
  const login = useAuthStore((s) => s.login);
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
      router.push(
        role === "FINANCE" || role === "ADMIN"
          ? "/finance/reconciliation/dashboard"
          : "/executive/overview"
      );
    } catch {
      setError("root", { message: "Email hoặc mật khẩu không đúng" });
    }
  };

  return (
    <div className="scr dk" style={{ display: "grid", gridTemplateColumns: "520px 1fr", height: "100vh" }}>
      {/* LEFT — form */}
      <div style={{
        background: "var(--dk1)",
        borderRight: "1px solid var(--dk-border)",
        padding: "48px 56px",
        display: "flex",
        flexDirection: "column",
        position: "relative",
        overflow: "hidden",
      }}>
        {/* grid bg */}
        <svg style={{ position: "absolute", inset: 0, opacity: 0.06, pointerEvents: "none" }} viewBox="0 0 520 800">
          <defs>
            <pattern id="grd" width="32" height="32" patternUnits="userSpaceOnUse">
              <path d="M32 0H0V32" fill="none" stroke="#1e90ff" strokeWidth=".6" />
            </pattern>
          </defs>
          <rect width="520" height="800" fill="url(#grd)" />
        </svg>

        <div style={{ position: "relative", display: "flex", flexDirection: "column", height: "100%" }}>
          {/* brand */}
          <div className="brand" style={{ fontSize: 18 }}>
            <div className="brand-mark" style={{ width: 28, height: 28, fontSize: 12 }}>Đ</div>
            <span>ĐỐI SOÁT</span>
          </div>
          <div style={{ marginTop: 8, fontSize: 11, color: "var(--dk-text2)", letterSpacing: ".06em", textTransform: "uppercase" }}>
            Hệ thống đối soát giao dịch · v3.4.1
          </div>

          {/* form */}
          <div style={{ marginTop: "auto", marginBottom: "auto", maxWidth: 340, width: "100%" }}>
            <div style={{ fontFamily: "var(--display)", fontSize: 24, fontWeight: 600, color: "var(--dk-text0)", letterSpacing: "-.01em", lineHeight: 1.15 }}>
              Đăng nhập
            </div>
            <div style={{ fontSize: 11, color: "var(--dk-text2)", marginTop: 6, marginBottom: 24 }}>
              Chọn workspace, nhập tài khoản nội bộ. Hai bước xác thực bằng OTP / TOTP.
            </div>

            {/* role chips */}
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 6, marginBottom: 18 }}>
              <RoleChip label="Kế toán" desc="finance@psp.vn" active={roleHint === "FINANCE"} onClick={() => selectRole("FINANCE")} />
              <RoleChip label="CFO" desc="cfo@psp.vn" active={roleHint === "CFO"} onClick={() => selectRole("CFO")} />
            </div>

            <form onSubmit={handleSubmit(onSubmit)}>
              <DKField label="Email công ty">
                <input
                  type="email"
                  {...register("email")}
                  style={{ width: "100%", background: "var(--dk2)", border: "1px solid var(--dk-border2)", borderRadius: 3, padding: "9px 12px", fontFamily: "var(--mono)", fontSize: 12, color: "var(--dk-text0)", outline: "none" }}
                />
                {errors.email && <div style={{ fontSize: 10, color: "#ff6b6b", marginTop: 4 }}>{errors.email.message}</div>}
              </DKField>
              <div style={{ height: 12 }} />
              <DKField label="Mật khẩu">
                <input
                  type="password"
                  {...register("password")}
                  style={{ width: "100%", background: "var(--dk2)", border: "1px solid var(--dk-border2)", borderRadius: 3, padding: "9px 12px", fontFamily: "var(--mono)", fontSize: 12, color: "var(--dk-text0)", outline: "none" }}
                />
                {errors.password && <div style={{ fontSize: 10, color: "#ff6b6b", marginTop: 4 }}>{errors.password.message}</div>}
              </DKField>

              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginTop: 14 }}>
                <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 10, color: "var(--dk-text1)", cursor: "pointer" }}>
                  <input type="checkbox" defaultChecked style={{ accentColor: "#1e90ff" }} />
                  Ghi nhớ thiết bị · 30d
                </label>
                <span style={{ fontSize: 10, color: "var(--dk-blue)", cursor: "pointer" }}>Quên mật khẩu?</span>
              </div>

              {errors.root && (
                <div style={{ marginTop: 12, padding: "8px 12px", background: "rgba(255,74,74,.12)", border: "1px solid rgba(255,74,74,.3)", borderRadius: 3, fontSize: 11, color: "#ff9090" }}>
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
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  gap: 8,
                }}
              >
                {isSubmitting ? (
                  <><span className="spinner" style={{ borderTopColor: "#08111d", borderColor: "rgba(8,17,29,.3)" }} />Đang xử lý...</>
                ) : (
                  "ĐĂNG NHẬP →"
                )}
              </button>
              <div style={{ textAlign: "center", marginTop: 14, fontSize: 9.5, color: "var(--dk-text2)", letterSpacing: ".06em" }}>
                🔒 JWT · httpOnly · RBAC · IP allowlist
              </div>
            </form>
          </div>

          {/* status dots */}
          <div style={{ display: "flex", gap: 14, fontSize: 9.5, color: "var(--dk-text2)" }}>
            <StatusDot label="Auth · Keycloak" />
            <StatusDot label="DB · 8/8" />
            <StatusDot label="SLA 99.97%" />
          </div>
        </div>
      </div>

      {/* RIGHT — marquee panel */}
      <div style={{
        background: "var(--dk0)",
        padding: "48px 56px",
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
        position: "relative",
        overflow: "hidden",
      }}>
        {/* glow */}
        <div style={{ position: "absolute", right: -120, top: -120, width: 480, height: 480, borderRadius: "50%", background: "radial-gradient(circle, rgba(30,144,255,.16) 0%, rgba(30,144,255,0) 60%)", pointerEvents: "none" }} />

        <div style={{ position: "relative" }}>
          <div className="tiny" style={{ color: "var(--dk-text2)" }}>HÔM NAY · <ClientDate /></div>
          <div style={{ fontFamily: "var(--display)", fontSize: 34, fontWeight: 600, color: "var(--dk-text0)", lineHeight: 1.1, marginTop: 12, letterSpacing: "-.015em", maxWidth: 520 }}>
            Khớp <span style={{ color: "var(--dk-teal)" }}>96.5%</span> giao dịch tự động.
            Còn <span style={{ color: "#f5a623" }}>30 mục</span> chờ kế toán xử lý.
          </div>
          <div style={{ fontSize: 12, color: "var(--dk-text1)", marginTop: 14, lineHeight: 1.7, maxWidth: 480 }}>
            Engine đối soát chạy 06:00 ICT mỗi ngày. Sao kê VCB · CTB · Binance được đối chiếu với sổ nội bộ qua 12 luật khớp + ML tolerance.
          </div>
        </div>

        <div style={{ position: "relative", display: "grid", gridTemplateColumns: "repeat(3,1fr)", gap: 10, marginTop: 32 }}>
          {[
            { l: "MATCHED", v: "847", s: "+11 / hôm qua", c: "var(--dk-teal)" },
            { l: "PARTIAL", v: "23", s: "±0.5% tolerance", c: "#f5a623" },
            { l: "UNMATCHED", v: "7", s: "manual queue", c: "#ff4a4a" },
          ].map((m) => (
            <div key={m.l} style={{ background: "var(--dk1)", border: "1px solid var(--dk-border)", borderRadius: 4, padding: "14px 16px" }}>
              <div className="tiny" style={{ color: "var(--dk-text2)" }}>{m.l}</div>
              <div style={{ fontFamily: "var(--display)", fontSize: 28, fontWeight: 600, color: m.c, marginTop: 6, lineHeight: 1 }}>{m.v}</div>
              <div style={{ fontSize: 9.5, color: "var(--dk-text2)", marginTop: 6 }}>{m.s}</div>
            </div>
          ))}
        </div>

        <div style={{ position: "relative", borderTop: "1px solid var(--dk-border)", paddingTop: 20, marginTop: 32, fontSize: 10, color: "var(--dk-text2)", display: "flex", gap: 18 }}>
          <span>Chứng nhận: ISO 27001 · PCI-DSS L1</span>
          <span>·</span>
          <span>SOC2 Type II</span>
          <span style={{ marginLeft: "auto" }}>© 2024 LedgerX. v3.4.1 · build 8821a</span>
        </div>
      </div>
    </div>
  );
}

function RoleChip({ label, desc, active, onClick }: { label: string; desc: string; active: boolean; onClick: () => void }) {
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
        textAlign: "left",
      }}
    >
      <div style={{ fontSize: 11, fontWeight: 600, letterSpacing: ".02em" }}>{label}</div>
      <div style={{ fontSize: 9.5, opacity: 0.85, marginTop: 1 }}>{desc}</div>
    </div>
  );
}

function DKField({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <div style={{ fontSize: 9.5, color: "var(--dk-text1)", letterSpacing: ".1em", textTransform: "uppercase", marginBottom: 6, fontWeight: 500 }}>{label}</div>
      {children}
    </div>
  );
}

function StatusDot({ label }: { label: string }) {
  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
      <i style={{ display: "inline-block", width: 5, height: 5, borderRadius: "50%", background: "var(--dk-teal)" }} />
      {label}
    </span>
  );
}

function ClientDate() {
  const [d, setD] = useState("");
  useEffect(() => { setD(new Date().toLocaleDateString("vi-VN")); }, []);
  return <>{d}</>;
}
