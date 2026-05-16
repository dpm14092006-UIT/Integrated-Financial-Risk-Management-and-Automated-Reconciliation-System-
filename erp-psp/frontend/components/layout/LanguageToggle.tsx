"use client";

import { Languages } from "lucide-react";
import { useLanguage } from "../../lib/i18n";

export function LanguageToggle({ theme = "finance" }: { theme?: "finance" | "cfo" | "auth" }) {
  const { locale, setLocale, t } = useLanguage();
  const dark = theme === "cfo" || theme === "auth";
  return (
    <div
      className={`inline-flex items-center gap-1 rounded-full border p-1 text-[11px] ${
        dark ? "border-cfo-border bg-cfo-bg2 text-cfo-text1" : "border-fin-border bg-white text-fin-text1"
      }`}
      title={t("language")}
    >
      <Languages size={14} />
      {(["vi", "en"] as const).map((item) => (
        <button
          key={item}
          type="button"
          onClick={() => setLocale(item)}
          className={`rounded-full px-2 py-0.5 font-semibold transition ${
            locale === item
              ? dark
                ? "bg-cfo-blue text-white"
                : "bg-fin-green-dk text-white"
              : dark
                ? "text-cfo-text2 hover:text-cfo-text0"
                : "text-fin-text2 hover:text-fin-text0"
          }`}
        >
          {item.toUpperCase()}
        </button>
      ))}
    </div>
  );
}

