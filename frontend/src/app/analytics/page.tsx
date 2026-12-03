"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { AlarmClock, CheckCircle2, Clock, FileStack, Files, ScanText, ShieldAlert, Wallet } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { NativeSelect } from "@/components/ui/input";
import { AreaChart, HBars, RiskStack } from "@/components/analytics-charts";
import { PageHeader } from "@/components/page-header";
import { api, type AnalyticsOverview } from "@/lib/api";

const money = (v: number, cur: string) =>
  `${cur === "—" ? "" : cur + " "}${v.toLocaleString(undefined, { maximumFractionDigits: v >= 1000 ? 0 : 2 })}`;
const dur = (s: number | null) => (s == null ? "—" : s < 90 ? `${Math.round(s)} s` : s < 5400 ? `${(s / 60).toFixed(1)} min` : `${(s / 3600).toFixed(1)} h`);

function Kpi({ label, value, hint, icon: Icon }: { label: string; value: string | number; hint?: string; icon: React.ElementType }) {
  return (
    <Card className="glass-hover">
      <CardContent className="p-5">
        <div className="flex items-center justify-between">
          <span className="text-sm text-muted-foreground">{label}</span>
          <span className="grid h-9 w-9 place-items-center rounded-xl bg-primary/10 text-primary"><Icon className="h-[18px] w-[18px]" /></span>
        </div>
        <div className="mt-3 text-3xl font-semibold tracking-tight tabular-nums">{value}</div>
        {hint && <div className="mt-1 text-xs text-muted-foreground">{hint}</div>}
      </CardContent>
    </Card>
  );
}

export default function AnalyticsPage() {
  const [days, setDays] = useState(30);
  const [data, setData] = useState<AnalyticsOverview | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<AnalyticsOverview>(`/api/analytics/overview?days=${days}`).then(setData).catch((e) => setError(e.message));
  }, [days]);

  const k = data?.kpis;
  const spend = data?.spend_by_currency ?? [];
  return (
    <div className="mx-auto max-w-7xl space-y-6">
      <PageHeader eyebrow="Overview" title="Analytics" description="Volume, spend, risk and processing performance across every document.">
        <NativeSelect value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="Time range">
          {[7, 30, 90, 180].map((d) => <option key={d} value={d}>Last {d} days</option>)}
        </NativeSelect>
      </PageHeader>
      {error && <p className="text-sm text-destructive">{error}</p>}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi label="Documents" value={k?.documents ?? "—"} hint={`${k?.documents_in_range ?? 0} uploaded in the last ${days} days`} icon={FileStack} />
        <Kpi label="Avg. processing time" value={dur(k?.avg_processing_seconds ?? null)} hint="Upload → fully analysed" icon={Clock} />
        <Kpi label="Straight-through" value={k?.straight_through_pct == null ? "—" : `${k.straight_through_pct}%`} hint="Completed without needing review" icon={CheckCircle2} />
        <Kpi label="Invoice spend" value={spend.length ? money(spend[0].amount, spend[0].currency) : "—"}
          hint={spend.length > 1 ? `+ ${spend.slice(1).map((s) => money(s.amount, s.currency)).join(", ")}` : "Total of extracted invoice totals"} icon={Wallet} />
        <Kpi label="Pages processed" value={k?.pages?.toLocaleString() ?? "—"} hint={`${k?.ocr_documents ?? 0} documents needed OCR`} icon={Files} />
        <Kpi label="High / critical risk" value={k?.high_risk ?? "—"} hint="Documents at the top risk levels" icon={ShieldAlert} />
        <Kpi label="Pending approvals" value={k?.pending_approvals ?? "—"} hint="Waiting for a decision" icon={ScanText} />
        <Kpi label="Overdue approvals" value={k?.overdue_approvals ?? "—"} hint="Past their due date" icon={AlarmClock} />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader><CardTitle className="text-base">Documents uploaded per day</CardTitle><CardDescription>Last {days} days</CardDescription></CardHeader>
          <CardContent>{data ? <AreaChart data={data.timeseries} valueKey="uploaded" label="Documents" /> : <div className="h-[200px]" />}</CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle className="text-base">Risk mix by week</CardTitle><CardDescription>Documents by highest risk level, last 8 weeks</CardDescription></CardHeader>
          <CardContent>{data ? <RiskStack data={data.risk_by_week} /> : <div className="h-[220px]" />}</CardContent>
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card>
          <CardHeader><CardTitle className="text-base">Spend by vendor</CardTitle><CardDescription>Invoices, receipts and POs · vendor names linked (e.g. “Acme Ltd” = “ACME Limited”)</CardDescription></CardHeader>
          <CardContent>
            <HBars rows={(data?.spend_by_vendor ?? []).map((v) => ({ label: v.vendor, value: v.amount, sub: `${v.documents} doc${v.documents === 1 ? "" : "s"}` }))}
              format={(v) => money(v, data?.spend_by_vendor[0]?.currency ?? "")} empty="No invoice totals extracted yet" />
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle className="text-base">Processing time by type</CardTitle><CardDescription>Average from upload to completed analysis</CardDescription></CardHeader>
          <CardContent>
            <HBars rows={(data?.processing_by_type ?? []).map((p) => ({ label: p.doc_type, value: p.avg_seconds, sub: `${p.documents} doc${p.documents === 1 ? "" : "s"}` }))}
              format={(v) => dur(v)} empty="Timing is recorded for documents analysed from now on" />
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle className="text-base">Risk findings by category</CardTitle><CardDescription>Across all documents</CardDescription></CardHeader>
          <CardContent><HBars rows={(data?.risk_categories ?? []).map((c) => ({ label: c.category, value: c.count }))} empty="No findings yet" /></CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="flex-row items-center justify-between space-y-0">
          <div><CardTitle className="text-base">Document types</CardTitle><CardDescription className="mt-1">Auto-classified, including your custom types</CardDescription></div>
          <Link href="/document-types" className="text-sm text-primary hover:underline">Manage types</Link>
        </CardHeader>
        <CardContent><HBars rows={(data?.doc_types ?? []).map((t) => ({ label: t.doc_type, value: t.count }))} /></CardContent>
      </Card>
    </div>
  );
}
