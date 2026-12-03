"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { Fingerprint, Gavel, ShieldAlert, ShieldCheck } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, NativeSelect } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { DistributionBars } from "@/components/charts";
import { EmptyState, PageHeader } from "@/components/page-header";
import { RISK_META, RISK_ORDER, ReviewBadge, RiskBadge } from "@/components/status";
import { api } from "@/lib/api";
import { titleCase } from "@/lib/utils";

interface RiskDoc {
  id: string;
  filename: string;
  doc_type: string | null;
  risk_level: string;
  risk_score: number;
  review_status: string;
  finding_count: number;
  pii_count: number;
  top_findings: { title: string; severity: string; category: string }[];
}
interface Overview {
  documents: RiskDoc[];
  by_category: Record<string, number>;
  by_regulation: Record<string, number>;
  by_severity: Record<string, number>;
  by_source: Record<string, number>;
  pii_entities: Record<string, number>;
  total_findings: number;
}

export default function RiskCenter() {
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [level, setLevel] = useState("");
  const [q, setQ] = useState("");

  useEffect(() => {
    api<Overview>("/api/documents/risk-overview").then(setData).catch((e) => setError(e.message));
  }, []);

  const docs = useMemo(
    () => (data?.documents ?? []).filter((d) => (!level || d.risk_level === level) && (!q || d.filename.toLowerCase().includes(q.toLowerCase()))),
    [data, level, q],
  );

  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader eyebrow="Intelligence" title="Risk & Compliance Center" description="Portfolio view of legal, financial, privacy and regulatory exposure across every analyzed document." />
      {error && <p className="mb-4 text-sm text-destructive">{error}</p>}

      {/* Severity tiles: status color + icon + label */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {RISK_ORDER.map((k) => {
          const { icon: Icon, color, label } = RISK_META[k];
          return (
            <Card key={k} className="glass-hover cursor-pointer" onClick={() => setLevel(level === k ? "" : k)}>
              <CardContent className="flex items-center gap-4 p-5">
                <span className="grid h-11 w-11 place-items-center rounded-xl bg-foreground/[0.04]">
                  <Icon className="h-5 w-5" style={{ color }} aria-hidden />
                </span>
                <div>
                  <div className="text-2xl font-semibold tabular-nums">{data?.by_severity[k] ?? 0}</div>
                  <div className="text-xs text-muted-foreground">{label}-severity findings</div>
                </div>
                {level === k && <Badge variant="glass" className="ml-auto">Filtered</Badge>}
              </CardContent>
            </Card>
          );
        })}
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base"><ShieldAlert className="h-4 w-4 text-primary" /> By category</CardTitle>
            <CardDescription>{data?.total_findings ?? 0} findings in total</CardDescription>
          </CardHeader>
          <CardContent><DistributionBars data={data?.by_category ?? {}} empty="No findings" /></CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base"><Gavel className="h-4 w-4 text-primary" /> Regulations referenced</CardTitle>
            <CardDescription>GDPR, HIPAA, PCI-DSS, SOX…</CardDescription>
          </CardHeader>
          <CardContent><DistributionBars data={data?.by_regulation ?? {}} empty="No regulatory findings" /></CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base"><Fingerprint className="h-4 w-4 text-primary" /> Personal data exposure</CardTitle>
            <CardDescription>Entities detected by Presidio</CardDescription>
          </CardHeader>
          <CardContent><DistributionBars data={data?.pii_entities ?? {}} empty="No PII detected" /></CardContent>
        </Card>
      </div>

      <Card className="mt-4">
        <CardHeader className="flex-row flex-wrap items-center justify-between gap-3 space-y-0">
          <div>
            <CardTitle className="text-base">Documents by risk</CardTitle>
            <CardDescription className="mt-1">Sorted by risk score — click a row to review findings</CardDescription>
          </div>
          <div className="flex gap-2">
            <Input className="w-56" placeholder="Filter by filename…" value={q} onChange={(e) => setQ(e.target.value)} />
            <NativeSelect value={level} onChange={(e) => setLevel(e.target.value)}>
              <option value="">All levels</option>
              {RISK_ORDER.map((k) => <option key={k} value={k}>{RISK_META[k].label}</option>)}
            </NativeSelect>
          </div>
        </CardHeader>
        {docs.length === 0 ? (
          <EmptyState icon={ShieldCheck} title="No risky documents" description="Analyzed documents with findings will appear here." />
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Document</TableHead>
                <TableHead>Risk</TableHead>
                <TableHead className="hidden md:table-cell">Top findings</TableHead>
                <TableHead className="hidden sm:table-cell">PII</TableHead>
                <TableHead>Review</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {docs.map((d) => (
                <TableRow key={d.id}>
                  <TableCell className="max-w-xs">
                    <Link href={`/documents/${d.id}`} className="block truncate font-medium hover:text-primary">{d.filename}</Link>
                    <div className="text-xs text-muted-foreground">{titleCase(d.doc_type)} · {d.finding_count} findings</div>
                  </TableCell>
                  <TableCell><RiskBadge level={d.risk_level} score={d.risk_score} /></TableCell>
                  <TableCell className="hidden max-w-md md:table-cell">
                    <div className="flex flex-wrap gap-1">
                      {d.top_findings.map((f, i) => {
                        const m = RISK_META[f.severity] ?? RISK_META.low;
                        const Icon = m.icon;
                        return (
                          <span key={i} className="inline-flex max-w-[16rem] items-center gap-1 truncate rounded-full border border-foreground/10 px-2 py-0.5 text-xs">
                            <Icon className="h-3 w-3 shrink-0" style={{ color: m.color }} aria-hidden />
                            <span className="truncate">{f.title}</span>
                          </span>
                        );
                      })}
                    </div>
                  </TableCell>
                  <TableCell className="hidden tabular-nums sm:table-cell">{d.pii_count || "—"}</TableCell>
                  <TableCell>{d.review_status === "none" ? <span className="text-xs text-muted-foreground">—</span> : <ReviewBadge status={d.review_status} />}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Card>
    </div>
  );
}
