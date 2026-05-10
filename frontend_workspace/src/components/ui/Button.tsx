import { ReactNode } from "react";

type ButtonVariant = "default" | "outline" | "ghost";

type ButtonProps = {
  label?: string;
  children?: ReactNode;
  onClick?: () => void;
  variant?: ButtonVariant;
  disabled?: boolean;
  className?: string;
};

const variantStyles: Record<ButtonVariant, Record<string, string>> = {
  default: {
    background: "#1b5c4a",
    color: "#fffaf2",
    border: "none",
    padding: "8px 14px",
    borderRadius: "10px",
    cursor: "pointer"
  },
  outline: {
    background: "white",
    color: "#374151",
    border: "1px solid #d1d5db",
    padding: "8px 14px",
    borderRadius: "6px",
    cursor: "pointer"
  },
  ghost: {
    background: "transparent",
    color: "#374151",
    border: "none",
    padding: "8px 14px",
    borderRadius: "6px",
    cursor: "pointer"
  }
};

export default function Button({
  label,
  children,
  onClick,
  variant = "default",
  disabled = false,
  className = ""
}: ButtonProps) {
  const baseStyle = variantStyles[variant];

  return (
    <button
      onClick={onClick}
      disabled={disabled}
      style={{
        ...baseStyle,
        opacity: disabled ? 0.5 : 1,
        cursor: disabled ? "not-allowed" : baseStyle.cursor
      }}
      className={className}
    >
      {label || children}
    </button>
  );
}
