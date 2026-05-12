"use client";

import { forwardRef, type ButtonHTMLAttributes } from "react";
import { cn } from "../../lib/cn";

type Variant = "primary" | "secondary" | "danger" | "ghost" | "import";
type Theme = "light" | "dark";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  theme?: Theme;
  size?: "sm" | "md";
}

const lightMap: Record<Variant, string> = {
  primary:
    "bg-fin-green-bg border-fin-green-md text-fin-green-dk hover:bg-fin-green-md hover:text-white",
  secondary: "bg-fin-bg1 border-fin-border2 text-fin-text1 hover:bg-fin-bg0 hover:text-fin-text0",
  danger: "bg-fin-red-bg border-fin-red-md text-fin-red-dk hover:bg-fin-red-md hover:text-white",
  ghost: "bg-transparent border-transparent text-fin-text2 hover:bg-fin-bg2",
  import: "bg-fin-blue-bg border-fin-blue-md text-fin-blue-dk hover:bg-fin-blue-md hover:text-white",
};

const darkMap: Record<Variant, string> = {
  primary: "bg-cfo-blue-dim border-cfo-blue text-cfo-blue hover:bg-cfo-blue hover:text-cfo-bg0",
  secondary: "bg-transparent border-cfo-border2 text-cfo-text1 hover:bg-cfo-bg2 hover:text-cfo-text0",
  danger: "bg-cfo-red-dim border-cfo-red text-cfo-red hover:bg-cfo-red hover:text-white",
  ghost: "bg-transparent border-transparent text-cfo-text2 hover:bg-cfo-bg2",
  import: "bg-cfo-blue-dim border-cfo-blue text-cfo-blue hover:bg-cfo-blue hover:text-cfo-bg0",
};

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "secondary", theme = "light", size = "md", className, children, ...rest },
  ref
) {
  const map = theme === "dark" ? darkMap : lightMap;
  const sizing = size === "sm" ? "px-2 py-1 text-[10px]" : "px-3 py-1.5 text-[11px]";
  return (
    <button
      ref={ref}
      className={cn("btn-base inline-flex items-center gap-1.5", sizing, map[variant], className)}
      {...rest}
    >
      {children}
    </button>
  );
});
