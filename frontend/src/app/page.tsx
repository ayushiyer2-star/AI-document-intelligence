"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowRight, BarChart3, Bot, Database, FileStack, Files, FileSearch, Inbox, ScanText, ShieldAlert, Sparkles, Upload, Workflow,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { DistributionBars, RiskLevelBars } from "@/components/charts";
import { EmptyState } from "@/components/page-header";
import { PROCESSING, RiskBadge, ReviewBadge, StatusBadge } from "@/components/status";
import { api, type DocumentSummary, type Stats } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDate, titleCase } from "@/lib/utils";

const CAPABILITIES = [
  { icon: Inbox, title: "Intelligent ingestion", text: "Upload, URL & webhook intake · virus scan · de-dup", href: "/documents" },
  { icon: ScanText, title: "OCR & understanding", text: "PaddleOCR + OpenCV · Docling layout & tables", href: "/documents" },
  { icon: Bot, title: "AI document chat", text: "Hybrid RAG with page-level citations", href: "/chat" },
  { icon: Sparkles, title: "Summarization", text: "Executive summaries, key points, entities", href: "/documents" },
  { icon: Database, title: "Structured extraction", text: "Typed schemas + custom fields", href: "/documents" },
  { icon: ShieldAlert, title: "Risk & compliance", text: "Rules + AI review + Presidio PII", href: "/risk" },
  { icon: Workflow, title: "Workflow automation", text: "LangGraph rules · n8n integrations", href: "/workflows" },
  { icon: BarChart3, title: "Analytics & insights", text: "Spend, risk trends, processing time · knowledge graph", href: "/analytics" },
];

function Kpi({ label, value, icon: Icon, hint }: { label: string; value: number | string; icon: React.ElementType; hint?: string }) {
  return (
    <Card className="glass-hover">
      <CardContent className="p-5">
        <div className="flex items-center justify-between">
          <span className="text-sm text-muted-foreground">{label}</span>
          <span className="grid h-9 w-9 place-items-center rounded-xl bg-primary/10 text-primary">
            <Icon className="h-[18px] w-[18px]" />
          </span>
        </div>
        <div className="mt-3 text-3xl font-semibold tracking-tight tabular-nums">{value}</div>
        {hint && <div className="mt-1 text-xs text-muted-foreground">{hint}</div>}
      </CardContent>
    </Card>
  );
}

function DocRow({ d }: { d: DocumentSummary }) {
  return (
    <Link href={`/documents/${d.id}`} className="flex items-center gap-3 rounded-xl px-3 py-2.5 transition-colors hover:bg-white/50 dark:hover:bg-white/[0.05]">
      <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-primary/10 text-primary">
        <FileStack className="h-4 w-4" />
      </span>
      <div className="min-w-0 flex-1">
        <div className="truncate text-sm font-medium">{d.filename}</div>
        <div className="truncate text-xs text-muted-foreground">
          {titleCase(d.doc_type)} · {formatDate(d.created_at)}
        </div>
      </div>
      <div className="flex shrink-0 items-center gap-1.5">
        <ReviewBadge status={d.review_status} />
        {d.status === "completed" ? <RiskBadge level={d.risk_level} score={d.risk_score} /> : <StatusBadge status={d.status} />}
      </div>
    </Link>
  );
}

export default function Dashboard() {
  const { me, can } = useAuth();
  const [stats, setStats] = useState<Stats | null>(null);
  const [recent, setRecent] = useState<DocumentSummary[]>([]);
  const [review, setReview] = useState<DocumentSummary[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = () =>
      Promise.all([
        api<Stats>("/api/documents/stats"),
        api<{ items: DocumentSummary[] }>("/api/documents?limit=8"),
        api<{ items: DocumentSummary[] }>("/api/documents?review_status=needs_review&limit=6"),
      ])
        .then(([s, r, n]) => {
          setStats(s);
          setRecent(r.items);
          setReview(n.items);
          setError(null);
        })
        .catch((e) => setError(e.message));
    load();
    const t = setInterval(load, 10_000);
    return () => clearInterval(t);
  }, []);

  const processing = recent.filter((d) => PROCESSING.has(d.status));
  const hour = new Date().getHours();
  const greeting = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";

  return (
    <div className="mx-auto max-w-7xl space-y-6">
      {/* Hero */}
      <Card className="relative overflow-hidden">
        <div className="pointer-events-none absolute -right-20 -top-24 h-72 w-72 rounded-full bg-gradient-to-br from-indigo-400/40 via-violet-400/30 to-sky-300/30 blur-3xl" />
        <CardContent className="relative flex flex-wrap items-center justify-between gap-6 p-6 md:p-8">
          <div className="max-w-2xl">
            <div className="text-sm text-muted-foreground">{greeting}{me ? `, ${me.username}` : ""}</div>
            <h1 className="mt-1 text-3xl font-semibold tracking-tight md:text-4xl">
              Your documents, <span className="text-gradient">understood.</span>
            </h1>
            <p className="mt-2 text-sm text-muted-foreground md:text-base">
              Ingest anything, extract what matters, surface risk, and let automations handle the rest. Everything runs on your private, local AI stack.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            {can("documents:write") && (
              <Button asChild size="lg">
                <Link href="/documents?upload=1"><Upload /> Upload documents</Link>
              </Button>
            )}
            <Button asChild size="lg" variant="secondary">
              <Link href="/chat"><Bot /> Ask AI</Link>
            </Button>
          </div>
        </CardContent>
      </Card>

      {error && (
        <Card className="border-red-500/30">
          <CardContent className="p-4 text-sm">
            <span className="font-medium">Can&apos;t reach the API.</span> <span className="text-muted-foreground">{error}. Check that the backend is running on port 8000.</span>
          </CardContent>
        </Card>
      )}

      {/* KPIs */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi label="Documents" value={stats?.total ?? "—"} icon={FileStack} hint={`${stats?.by_status?.completed ?? 0} fully analyzed`} />
        <Kpi label="Pages processed" value={stats?.pages?.toLocaleString() ?? "—"} icon={Files} hint="Across all formats" />
        <Kpi label="OCR'd documents" value={stats?.ocr_documents ?? "—"} icon={ScanText} hint="Scanned pages recognized" />
        <Kpi label="Awaiting review" value={stats?.needs_review ?? "—"} icon={ShieldAlert} hint="Flagged by risk or rules" />
      </div>

      {/* Analytics */}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Risk posture</CardTitle>
            <CardDescription>Documents by highest risk level</CardDescription>
          </CardHeader>
          <CardContent>
            <RiskLevelBars data={stats?.by_risk ?? {}} />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Document types</CardTitle>
            <CardDescription>Auto-classified by the LLM</CardDescription>
          </CardHeader>
          <CardContent>
            <DistributionBars data={Object.fromEntries(Object.entries(stats?.by_type ?? {}).filter(([k]) => k !== "unknown"))} />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Processing pipeline</CardTitle>
            <CardDescription>Scan → parse/OCR → index → analyze</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {processing.length === 0 ? (
              <div className="glass-subtle rounded-xl p-4 text-sm text-muted-foreground">Queue is clear. New uploads appear here live.</div>
            ) : (
              processing.map((d) => (
                <Link key={d.id} href={`/documents/${d.id}`} className="block rounded-xl p-2 hover:bg-white/40 dark:hover:bg-white/[0.04]">
                  <div className="flex items-center justify-between gap-2 text-sm">
                    <span className="truncate font-medium">{d.filename}</span>
                    <StatusBadge status={d.status} />
                  </div>
                  <Progress value={d.progress} className="mt-2" />
                </Link>
              ))
            )}
            <div className="grid grid-cols-2 gap-2 pt-1">
              {["completed", "failed"].map((s) => (
                <div key={s} className="glass-subtle rounded-lg px-3 py-2">
                  <div className="text-lg font-semibold tabular-nums">{stats?.by_status?.[s] ?? 0}</div>
                  <div className="text-xs text-muted-foreground">{titleCase(s)}</div>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Lists */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="flex-row items-center justify-between space-y-0">
            <div>
              <CardTitle className="text-base">Review queue</CardTitle>
              <CardDescription className="mt-1">Needs a human decision</CardDescription>
            </div>
            <Button asChild variant="ghost" size="sm"><Link href="/risk">Risk center <ArrowRight /></Link></Button>
          </CardHeader>
          <CardContent className="space-y-0.5 px-2">
            {review.length === 0 ? <EmptyState icon={ShieldAlert} title="All clear" description="Nothing is waiting for review." /> : review.map((d) => <DocRow key={d.id} d={d} />)}
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="flex-row items-center justify-between space-y-0">
            <div>
              <CardTitle className="text-base">Recent documents</CardTitle>
              <CardDescription className="mt-1">Latest ingested files</CardDescription>
            </div>
            <Button asChild variant="ghost" size="sm"><Link href="/documents">View all <ArrowRight /></Link></Button>
          </CardHeader>
          <CardContent className="space-y-0.5 px-2">
            {recent.length === 0 ? (
              <EmptyState icon={FileSearch} title="No documents yet" description="Upload a PDF, scan or Office file to get started." />
            ) : (
              recent.map((d) => <DocRow key={d.id} d={d} />)
            )}
          </CardContent>
        </Card>
      </div>

      {/* Capabilities */}
      <div>
        <h2 className="mb-3 text-sm font-semibold uppercase tracking-[0.12em] text-muted-foreground">Platform capabilities</h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {CAPABILITIES.map(({ icon: Icon, title, text, href }) => (
            <Link key={title} href={href} className="glass glass-hover group rounded-xl p-4">
              <Icon className="h-5 w-5 text-primary" />
              <div className="mt-3 flex items-center gap-1 text-sm font-semibold">
                {title} <ArrowRight className="h-3.5 w-3.5 opacity-0 transition-opacity group-hover:opacity-100" />
              </div>
              <div className="mt-1 text-xs text-muted-foreground">{text}</div>
            </Link>
          ))}
        </div>
      </div>
    </div>
  );
}
