import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold transition-colors",
  {
    variants: {
      variant: {
        default: "bg-[rgba(27,92,74,0.12)] text-[#1b5c4a]",
        success: "bg-[rgba(22,163,74,0.12)] text-[#15803d]",
        warning: "bg-[rgba(217,119,6,0.12)] text-[#b45309]",
        destructive: "bg-[rgba(217,72,15,0.12)] text-[#d9480f]",
        secondary: "bg-[rgba(0,0,0,0.06)] text-[#4a4a4a]",
        outline: "border border-current bg-transparent text-[#1a1a1a]",
      },
    },
    defaultVariants: { variant: "default" },
  },
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, variant, ...props }: BadgeProps) {
  return (
    <span className={cn(badgeVariants({ variant }), className)} {...props} />
  );
}
