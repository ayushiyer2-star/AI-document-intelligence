"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { forceCenter, forceCollide, forceLink, forceManyBody, forceSimulation, type SimulationNodeDatum } from "d3-force";
import { Maximize2, Network } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { EmptyState, PageHeader } from "@/components/page-header";
import { api, type GraphData, type GraphNode } from "@/lib/api";
import { titleCase } from "@/lib/utils";

type SimNode = GraphNode & SimulationNodeDatum;
type SimLink = { source: SimNode; target: SimNode; relation: string };

// Identity colours + shape (documents are rounded squares, entities circles) so kind never relies on colour alone
const KIND = {
  document: { color: "#4f46e5", label: "Document" },
  organization: { color: "#0d9488", label: "Organization" },
  person: { color: "#c026d3", label: "Person" },
} as const;

export default function GraphPage() {
  const router = useRouter();
  const [data, setData] = useState<GraphData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [nodes, setNodes] = useState<SimNode[]>([]);
  const [links, setLinks] = useState<SimLink[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [hover, setHover] = useState<SimNode | null>(null);
  const [query, setQuery] = useState("");
  const [sharedOnly, setSharedOnly] = useState(false);
  const [view, setView] = useState({ x: 0, y: 0, k: 1 });
  const wrap = useRef<HTMLDivElement>(null);
  const drag = useRef<{ x: number; y: number } | null>(null);
  const size = { w: 1100, h: 640 };

  useEffect(() => {
    api<GraphData>("/api/analytics/graph").then(setData).catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    if (!data) return;
    const keep = new Set(data.nodes.filter((n) => n.kind === "document" || !sharedOnly || (n.degree ?? 0) > 1).map((n) => n.id));
    const ns: SimNode[] = data.nodes.filter((n) => keep.has(n.id)).map((n) => ({ ...n }));
    const byId = new Map(ns.map((n) => [n.id, n]));
    const ls = data.links.filter((l) => byId.has(l.source) && byId.has(l.target))
      .map((l) => ({ source: byId.get(l.source)!, target: byId.get(l.target)!, relation: l.relation }));
    const sim = forceSimulation(ns)
      .force("link", forceLink<SimNode, SimLink>(ls).id((d) => d.id).distance(70).strength(0.6))
      .force("charge", forceManyBody().strength(-180))
      .force("center", forceCenter(size.w / 2, size.h / 2))
      .force("collide", forceCollide(18))
      .stop();
    for (let i = 0; i < 300; i++) sim.tick();
    setNodes(ns);
    setLinks(ls);
    setView({ x: 0, y: 0, k: 1 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, sharedOnly]);

  const neighbours = useMemo(() => {
    if (!selected) return null;
    const s = new Set([selected]);
    links.forEach((l) => { if (l.source.id === selected) s.add(l.target.id); if (l.target.id === selected) s.add(l.source.id); });
    return s;
  }, [selected, links]);
  const q = query.trim().toLowerCase();
  const match = (n: SimNode) => !q || n.label.toLowerCase().includes(q) || (n.aliases ?? []).some((a) => a.toLowerCase().includes(q));
  const dim = (n: SimNode) => (neighbours ? !neighbours.has(n.id) : q ? !match(n) : false);
  const radius = (n: SimNode) => (n.kind === "document" ? 9 : 6 + Math.min(10, (n.degree ?? 1) * 2));

  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader eyebrow="Overview" title="Knowledge graph" description="Every document linked to the companies and people it names. Entity linking merges spellings like “Acme Ltd” and “ACME Limited”.">
        <Button variant="secondary" onClick={() => { setView({ x: 0, y: 0, k: 1 }); setSelected(null); }}><Maximize2 /> Reset view</Button>
      </PageHeader>
      {error && <p className="mb-4 text-sm text-destructive">{error}</p>}
      <div className="mb-3 flex flex-wrap items-center gap-3">
        <Input className="w-72" placeholder="Find a company, person or document…" value={query} onChange={(e) => setQuery(e.target.value)} />
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="accent-[hsl(var(--primary))]" checked={sharedOnly} onChange={(e) => setSharedOnly(e.target.checked)} /> Only entities shared by 2+ documents</label>
        <div className="ml-auto flex flex-wrap gap-3 text-xs">
          {Object.entries(KIND).map(([k, v]) => (
            <span key={k} className="inline-flex items-center gap-1.5">
              <span className={k === "document" ? "h-3 w-3 rounded-[3px]" : "h-3 w-3 rounded-full"} style={{ background: v.color }} /> {v.label}
            </span>
          ))}
          {data && <span className="text-muted-foreground">{data.stats.documents} documents · {data.stats.entities} entities · {data.stats.shared_entities} shared</span>}
        </div>
      </div>
      <Card className="overflow-hidden">
        {data && nodes.length === 0 ? (
          <EmptyState icon={Network} title="Nothing to connect yet" description="Entities appear once documents are analysed (vendors, customers, parties, people)." />
        ) : (
          <div ref={wrap} className="relative">
            <svg viewBox={`0 0 ${size.w} ${size.h}`} className="h-[66vh] w-full cursor-grab touch-none select-none active:cursor-grabbing" role="img" aria-label="Knowledge graph"
              onWheel={(e) => { const k = Math.min(4, Math.max(0.3, view.k * (e.deltaY < 0 ? 1.12 : 0.89))); setView({ ...view, k }); }}
              onPointerDown={(e) => { drag.current = { x: e.clientX - view.x, y: e.clientY - view.y }; }}
              onPointerMove={(e) => { if (drag.current) setView({ ...view, x: e.clientX - drag.current.x, y: e.clientY - drag.current.y }); }}
              onPointerUp={() => (drag.current = null)} onPointerLeave={() => (drag.current = null)}
              onClick={(e) => { if (e.target === e.currentTarget) setSelected(null); }}>
              <g transform={`translate(${view.x},${view.y}) translate(${size.w / 2},${size.h / 2}) scale(${view.k}) translate(${-size.w / 2},${-size.h / 2})`}>
                {links.map((l, i) => {
                  const on = neighbours && neighbours.has(l.source.id) && neighbours.has(l.target.id) && (l.source.id === selected || l.target.id === selected);
                  return <line key={i} x1={l.source.x} y1={l.source.y} x2={l.target.x} y2={l.target.y}
                    stroke="currentColor" strokeOpacity={on ? 0.55 : neighbours ? 0.05 : 0.14} strokeWidth={on ? 1.6 : 1} />;
                })}
                {nodes.map((n) => {
                  const r = radius(n), c = KIND[n.kind].color, faded = dim(n);
                  return (
                    <g key={n.id} transform={`translate(${n.x},${n.y})`} opacity={faded ? 0.18 : 1} className="cursor-pointer"
                      onMouseEnter={() => setHover(n)} onMouseLeave={() => setHover(null)}
                      onClick={(e) => { e.stopPropagation(); if (n.kind === "document" && selected === n.id) router.push(`/documents/${n.document_id}`); else setSelected(n.id === selected ? null : n.id); }}>
                      {n.kind === "document"
                        ? <rect x={-r} y={-r} width={r * 2} height={r * 2} rx={3} fill={c} stroke="hsl(var(--card))" strokeWidth={2} />
                        : <circle r={r} fill={c} stroke="hsl(var(--card))" strokeWidth={2} />}
                      {(n.kind !== "document" && (n.degree ?? 0) > 1) || selected === n.id || (q && match(n)) ? (
                        <text y={-r - 5} textAnchor="middle" className="fill-foreground text-[11px] font-medium" style={{ paintOrder: "stroke", stroke: "hsl(var(--card))", strokeWidth: 3 }}>
                          {n.label.length > 28 ? n.label.slice(0, 27) + "…" : n.label}
                        </text>
                      ) : null}
                    </g>
                  );
                })}
              </g>
            </svg>
            {hover && (
              <div className="glass-strong pointer-events-none absolute left-4 top-4 max-w-xs rounded-xl p-3 text-xs">
                <div className="font-semibold">{hover.label}</div>
                <div className="text-muted-foreground">{KIND[hover.kind].label}{hover.kind === "document" ? ` · ${titleCase(hover.doc_type)}${hover.risk_level ? ` · ${titleCase(hover.risk_level)} risk` : ""}` : ` · in ${hover.degree} document${hover.degree === 1 ? "" : "s"}`}</div>
                {hover.aliases && hover.aliases.length > 1 && <div className="mt-1 text-muted-foreground">Also written as: {hover.aliases.filter((a) => a !== hover.label).join(", ")}</div>}
                <div className="mt-1 text-muted-foreground">{hover.kind === "document" ? "Click to highlight · click again to open" : "Click to highlight its documents"}</div>
              </div>
            )}
          </div>
        )}
      </Card>
      <p className="mt-2 text-xs text-muted-foreground">Scroll to zoom · drag to pan · click a node to highlight its connections.</p>
    </div>
  );
}
