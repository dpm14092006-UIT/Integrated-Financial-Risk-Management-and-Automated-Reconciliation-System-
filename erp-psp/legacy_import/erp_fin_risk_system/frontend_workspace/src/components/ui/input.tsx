import { cn } from "@/lib/utils";

export function Input({
  className,
  ...props
}: React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      className={cn(
        "flex h-9 w-full rounded-lg border border-[rgba(0,0,0,0.12)] bg-white/70 px-3 py-1",
        "text-sm placeholder:text-[#9ca3af] outline-none",
        "focus:border-[#1b5c4a] focus:ring-2 focus:ring-[rgba(27,92,74,0.15)]",
        "disabled:cursor-not-allowed disabled:opacity-50",
        className,
      )}
      {...props}
    />
  );
}
