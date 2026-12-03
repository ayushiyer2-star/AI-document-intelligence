import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium whitespace-nowrap backdrop-blur-sm transition-colors",
  {
    variants: {
      variant: {
        default: "border-transparent bg-primary/90 text-primary-foreground",
        secondary: "border-white/60 bg-white/50 text-foreground dark:border-white/10 dark:bg-white/[0.07]",
        outline: "border-foreground/15 bg-transparent text-foreground",
        destructive: "border-transparent bg-destructive text-destructive-foreground",
        success: "border-emerald-500/25 bg-emerald-500/10 text-emerald-800 dark:text-emerald-200",
        warning: "border-amber-500/30 bg-amber-500/10 text-amber-800 dark:text-amber-200",
        danger: "border-red-500/25 bg-red-500/10 text-red-800 dark:text-red-200",
        info: "border-sky-500/25 bg-sky-500/10 text-sky-800 dark:text-sky-200",
        glass: "border-white/60 bg-white/45 text-foreground dark:border-white/10 dark:bg-white/[0.06]",
      },
    },
    defaultVariants: { variant: "default" },
  },
);

export interface BadgeProps extends React.HTMLAttributes<HTMLDivElement>, VariantProps<typeof badgeVariants> {}

function Badge({ className, variant, ...props }: BadgeProps) {
  return <div className={cn(badgeVariants({ variant }), className)} {...props} />;
}

export { Badge, badgeVariants };
