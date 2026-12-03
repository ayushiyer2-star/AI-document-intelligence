import * as React from "react";
import { cn } from "@/lib/utils";

const field =
  "w-full rounded-lg border border-white/70 bg-white/55 text-sm shadow-[inset_0_1px_2px_rgb(0_0_0/0.04)] backdrop-blur-md transition-colors placeholder:text-muted-foreground/80 focus-visible:border-primary/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40 disabled:cursor-not-allowed disabled:opacity-50 dark:border-white/10 dark:bg-white/[0.04]";

const Input = React.forwardRef<HTMLInputElement, React.ComponentProps<"input">>(({ className, type, ...props }, ref) => (
  <input type={type} className={cn(field, "flex h-9 px-3 py-1", className)} ref={ref} {...props} />
));
Input.displayName = "Input";

const Textarea = React.forwardRef<HTMLTextAreaElement, React.ComponentProps<"textarea">>(({ className, ...props }, ref) => (
  <textarea className={cn(field, "flex min-h-[60px] px-3 py-2", className)} ref={ref} {...props} />
));
Textarea.displayName = "Textarea";

const NativeSelect = React.forwardRef<HTMLSelectElement, React.ComponentProps<"select">>(({ className, ...props }, ref) => (
  <select className={cn(field, "flex h-9 w-auto px-2.5 [&>option]:bg-background", className)} ref={ref} {...props} />
));
NativeSelect.displayName = "NativeSelect";

export { Input, Textarea, NativeSelect };
