import { RISK_META, RISK_ORDER } from "@/components/status";
import { titleCase } from "@/lib/utils";

/**
 * Horizontal magnitude bars (dataviz: single sequential hue, thin marks, 4px rounded data-end,
 * values direct-labeled in text tokens, tooltip via title, table-equivalent list semantics).
 */
export function DistributionBars({ data, empty = "No data yet", max: maxRows = 8 }: { data: Record<string, number>; empty?: string; max?: number }) {
  const rows = Object.entries(data)
    .sort((a, b) => b[1] - a[1])
    .slice(0, maxRows);
  const max = Math.max(1, ...rows.map(([, v]) => v));
  if (!rows.length) return <p className="py-6 text-center text-sm text-muted-foreground">{empty}</p>;
  return (
    <ul className="space-y-2.5">
      {rows.map(([k, v]) => (
        <li key={k} className="group" title={`${titleCase(k)}: ${v}`}>
          <div className="mb-1 flex items-center justify-between text-xs">
            <span className="text-foreground">{titleCase(k)}</span>
            <span className="tabular-nums text-muted-foreground">{v}</span>
          </div>
          <div className="h-2 rounded-full bg-foreground/[0.06]">
            <div className="h-2 rounded-full bg-seq transition-all duration-700 group-hover:brightness-110" style={{ width: `${(v / max) * 100}%` }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

/** Risk levels: status palette, always icon + label + count (never color alone). */
export function RiskLevelBars({ data }: { data: Record<string, number> }) {
  const total = RISK_ORDER.reduce((n, k) => n + (data[k] ?? 0), 0);
  if (!total) return <p className="py-6 text-center text-sm text-muted-foreground">No analyzed documents yet</p>;
  return (
    <div>
      {/* Stacked overview bar with 2px surface gaps between segments */}
      <div className="flex h-3 gap-[2px] overflow-hidden rounded-full" role="img" aria-label="Risk level share">
        {RISK_ORDER.filter((k) => data[k]).map((k) => (
          <div key={k} className="h-full first:rounded-l-full last:rounded-r-full" style={{ width: `${((data[k] ?? 0) / total) * 100}%`, background: RISK_META[k].color }} title={`${RISK_META[k].label}: ${data[k]}`} />
        ))}
      </div>
      <ul className="mt-4 grid grid-cols-2 gap-2">
        {RISK_ORDER.map((k) => {
          const { icon: Icon, color, label } = RISK_META[k];
          const v = data[k] ?? 0;
          return (
            <li key={k} className="glass-subtle flex items-center gap-2.5 rounded-lg px-3 py-2">
              <Icon className="h-4 w-4 shrink-0" style={{ color }} aria-hidden />
              <span className="text-sm">{label}</span>
              <span className="ml-auto text-sm font-semibold tabular-nums">{v}</span>
              <span className="w-9 text-right text-xs tabular-nums text-muted-foreground">{Math.round((v / total) * 100)}%</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/** Semicircle gauge for a single 0-100 risk score (hero-number form with a status-colored arc). */
export function RiskGauge({ score, level }: { score: number | null; level: string | null }) {
  const value = Math.max(0, Math.min(100, score ?? 0));
  const meta = RISK_META[level ?? "low"] ?? RISK_META.low;
  const Icon = meta.icon;
  const r = 52;
  const c = Math.PI * r;
  return (
    <div className="flex flex-col items-center">
      <svg viewBox="0 0 128 72" className="w-44" role="img" aria-label={`Risk score ${Math.round(value)} of 100, ${meta.label}`}>
        <path d="M12 64 A52 52 0 0 1 116 64" fill="none" stroke="currentColor" strokeOpacity="0.08" strokeWidth="10" strokeLinecap="round" />
        <path
          d="M12 64 A52 52 0 0 1 116 64"
          fill="none"
          stroke={meta.color}
          strokeWidth="10"
          strokeLinecap="round"
          strokeDasharray={`${(value / 100) * c} ${c}`}
          style={{ transition: "stroke-dasharray 0.8s ease" }}
        />
        <text x="64" y="58" textAnchor="middle" className="fill-foreground" style={{ fontSize: 22, fontWeight: 600 }}>
          {score == null ? "—" : Math.round(value)}
        </text>
      </svg>
      <div className="mt-1 flex items-center gap-1.5 text-sm font-medium">
        <Icon className="h-4 w-4" style={{ color: meta.color }} aria-hidden /> {level ? `${meta.label} risk` : "Not analyzed"}
      </div>
    </div>
  );
}
