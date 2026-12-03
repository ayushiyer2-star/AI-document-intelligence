import {
  AlertTriangle, Bug, CheckCircle2, Clock, Loader2, OctagonAlert, ShieldAlert, ShieldCheck, XCircle,
  type LucideIcon,
} from "lucide-react";
import { cn, titleCase } from "@/lib/utils";

/** Status colors are reserved (dataviz status palette) and always paired with an icon + text label. */
export const RISK_META: Record<string, { color: string; icon: LucideIcon; label: string }> = {
  low: { color: "var(--status-good)", icon: ShieldCheck, label: "Low" },
  medium: { color: "var(--status-warning)", icon: AlertTriangle, label: "Medium" },
  high: { color: "var(--status-serious)", icon: ShieldAlert, label: "High" },
  critical: { color: "var(--status-critical)", icon: OctagonAlert, label: "Critical" },
};
export const RISK_ORDER = ["critical", "high", "medium", "low"] as const;

function Pill({ icon: Icon, color, children, spin, className }: { icon: LucideIcon; color: string; children: React.ReactNode; spin?: boolean; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-white/60 bg-white/50 px-2 py-0.5 text-xs font-medium text-foreground backdrop-blur-sm dark:border-white/10 dark:bg-white/[0.06]",
        className,
      )}
    >
      <Icon className={cn("h-3.5 w-3.5 shrink-0", spin && "animate-spin")} style={{ color }} aria-hidden />
      {children}
    </span>
  );
}

export function RiskBadge({ level, score }: { level?: string | null; score?: number | null }) {
  if (!level) return <span className="text-xs text-muted-foreground">—</span>;
  const m = RISK_META[level] ?? RISK_META.low;
  return (
    <Pill icon={m.icon} color={m.color}>
      {m.label}
      {score != null && <span className="tabular-nums text-muted-foreground">{Math.round(score)}</span>}
    </Pill>
  );
}

export const PROCESSING = new Set(["uploaded", "scanning", "parsing", "ocr", "indexing", "analyzing"]);

export function StatusBadge({ status }: { status: string }) {
  if (status === "completed") return <Pill icon={CheckCircle2} color="var(--status-good)">Completed</Pill>;
  if (status === "failed") return <Pill icon={XCircle} color="var(--status-critical)">Failed</Pill>;
  if (status === "quarantined") return <Pill icon={Bug} color="var(--status-critical)">Quarantined</Pill>;
  if (status === "uploaded") return <Pill icon={Clock} color="hsl(var(--muted-foreground))">Queued</Pill>;
  return (
    <Pill icon={Loader2} color="hsl(var(--primary))" spin>
      {status === "ocr" ? "OCR" : titleCase(status)}
    </Pill>
  );
}

const REVIEW_META: Record<string, { icon: LucideIcon; color: string }> = {
  needs_review: { icon: Clock, color: "var(--status-warning)" },
  approved: { icon: CheckCircle2, color: "var(--status-good)" },
  escalated: { icon: AlertTriangle, color: "var(--status-critical)" },
  rejected: { icon: XCircle, color: "var(--status-critical)" },
  archived: { icon: CheckCircle2, color: "hsl(var(--muted-foreground))" },
};

export function ReviewBadge({ status }: { status: string }) {
  if (!status || status === "none") return null;
  const m = REVIEW_META[status] ?? REVIEW_META.needs_review;
  return (
    <Pill icon={m.icon} color={m.color}>
      {titleCase(status)}
    </Pill>
  );
}
