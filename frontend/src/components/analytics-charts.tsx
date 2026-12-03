"use client";

import { useEffect, useRef, useState } from "react";
import { RISK_META, RISK_ORDER } from "@/components/status";
import { titleCase } from "@/lib/utils";

/* Charts follow the project's data-viz rules: one axis, thin marks with 4px rounded data ends, recessive
   grid, values and labels in text ink (never the series colour), a hover tooltip on every mark, a legend
   whenever there are 2+ series, and reserved status colours (always paired with a text label) for risk. */

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(600);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setWidth(Math.max(260, Math.floor(e.contentRect.width))));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, width] as const;
}

function Tooltip({ x, y, children }: { x: number; y: number; children: React.ReactNode }) {
  return (
    <div
      className="glass-strong pointer-events-none absolute z-10 min-w-36 -translate-x-1/2 -translate-y-full rounded-lg px-3 py-2 text-xs shadow-lg"
      style={{ left: x, top: y - 10 }}
    >
      {children}
    </div>
  );
}

const niceMax = (v: number) => {
  if (v <= 4) return 4;
  const p = Math.pow(10, Math.floor(Math.log10(v)));
  return Math.ceil(v / p) * p;
};
const fmtDay = (iso: string) => new Date(iso + "T00:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short" });

/** Single-series area chart with a crosshair tooltip (e.g. documents uploaded per day). */
export function AreaChart({ data, valueKey, label }: { data: Record<string, number | string>[]; valueKey: string; label: string }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const H = 200, pad = { l: 34, r: 12, t: 12, b: 26 };
  const vals = data.map((d) => Number(d[valueKey]) || 0);
  const max = niceMax(Math.max(1, ...vals));
  const iw = width - pad.l - pad.r, ih = H - pad.t - pad.b;
  const x = (i: number) => pad.l + (data.length <= 1 ? iw / 2 : (i / (data.length - 1)) * iw);
  const y = (v: number) => pad.t + ih - (v / max) * ih;
  const line = vals.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
  const area = `${line}L${x(vals.length - 1)},${pad.t + ih}L${x(0)},${pad.t + ih}Z`;
  const ticks = [0, max / 2, max];
  const labelEvery = Math.ceil(data.length / Math.max(2, Math.floor(iw / 70)));
  return (
    <div ref={ref} className="relative" onMouseLeave={() => setHover(null)}>
      <svg width={width} height={H} role="img" aria-label={label}
        onMouseMove={(e) => {
          const r = (e.currentTarget as SVGElement).getBoundingClientRect();
          const i = Math.round(((e.clientX - r.left - pad.l) / iw) * (data.length - 1));
          setHover(Math.max(0, Math.min(data.length - 1, i)));
        }}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={pad.l} x2={width - pad.r} y1={y(t)} y2={y(t)} stroke="currentColor" strokeOpacity={0.08} />
            <text x={pad.l - 8} y={y(t) + 4} textAnchor="end" className="fill-muted-foreground text-[10px]">{t}</text>
          </g>
        ))}
        <path d={area} fill="var(--seq)" fillOpacity={0.14} />
        <path d={line} fill="none" stroke="var(--seq)" strokeWidth={2} strokeLinejoin="round" />
        {data.map((d, i) => i % labelEvery === 0 && (
          <text key={i} x={x(i)} y={H - 6} textAnchor="middle" className="fill-muted-foreground text-[10px]">{fmtDay(String(d.date))}</text>
        ))}
        {hover !== null && (
          <g>
            <line x1={x(hover)} x2={x(hover)} y1={pad.t} y2={pad.t + ih} stroke="currentColor" strokeOpacity={0.25} strokeDasharray="3 3" />
            <circle cx={x(hover)} cy={y(vals[hover])} r={4.5} fill="var(--seq)" stroke="hsl(var(--card))" strokeWidth={2} />
          </g>
        )}
      </svg>
      {hover !== null && (
        <Tooltip x={x(hover)} y={y(vals[hover])}>
          <div className="text-muted-foreground">{fmtDay(String(data[hover].date))}</div>
          <div className="font-semibold tabular-nums">{vals[hover]} {label.toLowerCase()}</div>
        </Tooltip>
      )}
    </div>
  );
}

/** Weekly stacked bars of risk levels (status palette + legend; 2px gaps between segments). */
export function RiskStack({ data }: { data: { week: string; low: number; medium: number; high: number; critical: number }[] }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const H = 200, pad = { l: 30, r: 8, t: 10, b: 26 };
  const order = [...RISK_ORDER].reverse(); // low at the bottom
  const totals = data.map((d) => order.reduce((n, k) => n + d[k], 0));
  const max = niceMax(Math.max(1, ...totals));
  const iw = width - pad.l - pad.r, ih = H - pad.t - pad.b;
  const slot = iw / Math.max(1, data.length), bw = Math.min(34, slot * 0.6);
  const yv = (v: number) => (v / max) * ih;
  return (
    <div ref={ref} className="relative" onMouseLeave={() => setHover(null)}>
      <div className="mb-2 flex flex-wrap gap-3 text-xs">
        {RISK_ORDER.map((k) => (
          <span key={k} className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm" style={{ background: RISK_META[k].color }} />
            {RISK_META[k].label}
          </span>
        ))}
      </div>
      <svg width={width} height={H} role="img" aria-label="Documents by risk level per week">
        {[0, max / 2, max].map((t) => (
          <g key={t}>
            <line x1={pad.l} x2={width - pad.r} y1={pad.t + ih - yv(t)} y2={pad.t + ih - yv(t)} stroke="currentColor" strokeOpacity={0.08} />
            <text x={pad.l - 6} y={pad.t + ih - yv(t) + 4} textAnchor="end" className="fill-muted-foreground text-[10px]">{t}</text>
          </g>
        ))}
        {data.map((d, i) => {
          const cx = pad.l + slot * i + slot / 2;
          let acc = 0;
          const segs = order.filter((k) => d[k] > 0);
          return (
            <g key={d.week} onMouseEnter={() => setHover(i)}>
              <rect x={cx - slot / 2} y={pad.t} width={slot} height={ih} fill="transparent" />
              {segs.map((k, si) => {
                const h = yv(d[k]);
                const yTop = pad.t + ih - acc - h;
                acc += h;
                const top = si === segs.length - 1;
                return (
                  <rect key={k} x={cx - bw / 2} y={yTop + (si ? 0 : 0)} width={bw} height={Math.max(0, h - (top ? 0 : 2))}
                    rx={top ? 4 : 0} fill={RISK_META[k].color} opacity={hover === null || hover === i ? 1 : 0.45} />
                );
              })}
              <text x={cx} y={H - 6} textAnchor="middle" className="fill-muted-foreground text-[10px]">{fmtDay(d.week)}</text>
            </g>
          );
        })}
      </svg>
      {hover !== null && (
        <Tooltip x={pad.l + slot * hover + slot / 2} y={pad.t + ih - yv(totals[hover])}>
          <div className="mb-1 text-muted-foreground">Week of {fmtDay(data[hover].week)}</div>
          {RISK_ORDER.map((k) => (
            <div key={k} className="flex items-center justify-between gap-4">
              <span className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-sm" style={{ background: RISK_META[k].color }} />{RISK_META[k].label}</span>
              <span className="tabular-nums">{data[hover][k]}</span>
            </div>
          ))}
        </Tooltip>
      )}
    </div>
  );
}

/** Horizontal magnitude bars, direct-labelled, single hue. */
export function HBars({ rows, format, empty = "No data yet" }: {
  rows: { label: string; value: number; sub?: string }[];
  format?: (v: number) => string;
  empty?: string;
}) {
  const [hover, setHover] = useState<number | null>(null);
  if (!rows.length) return <p className="py-8 text-center text-sm text-muted-foreground">{empty}</p>;
  const max = Math.max(1, ...rows.map((r) => r.value));
  const f = format ?? ((v: number) => v.toLocaleString());
  return (
    <ul className="space-y-2.5" onMouseLeave={() => setHover(null)}>
      {rows.map((r, i) => (
        <li key={r.label + i} onMouseEnter={() => setHover(i)} title={`${r.label}: ${f(r.value)}${r.sub ? ` · ${r.sub}` : ""}`}>
          <div className="mb-1 flex items-center justify-between gap-3 text-xs">
            <span className="truncate">{titleCase(r.label)}</span>
            <span className="shrink-0 tabular-nums text-muted-foreground">{f(r.value)}{r.sub ? <span className="ml-1 opacity-70">· {r.sub}</span> : null}</span>
          </div>
          <div className="h-2 rounded-full bg-foreground/[0.06]">
            <div className="h-2 rounded-full bg-seq transition-all duration-500" style={{ width: `${(r.value / max) * 100}%`, opacity: hover === null || hover === i ? 1 : 0.5 }} />
          </div>
        </li>
      ))}
    </ul>
  );
}
