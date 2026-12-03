"use client";

import { BrainCircuit, CircleCheck, CircleX, Database, ExternalLink, HardDrive, KeyRound, Loader2, Radar, Search, Server, Workflow, Zap } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/page-header";
import { API_URL } from "@/lib/api";
import { useHealth } from "@/lib/health";

const SERVICES = [
  { key: "postgres", name: "PostgreSQL", role: "Metadata, results, audit", icon: Database },
  { key: "qdrant", name: "Qdrant", role: "Vector search", icon: Radar },
  { key: "elasticsearch", name: "Elasticsearch", role: "Keyword search (BM25)", icon: Search },
  { key: "redis", name: "Redis", role: "Celery broker & results", icon: Zap },
] as const;

const CONSOLES = [
  { name: "API docs (Swagger)", url: `${API_URL}/docs`, icon: Server },
  { name: "Keycloak", url: "http://localhost:8080", icon: KeyRound },
  { name: "n8n", url: "http://localhost:5678", icon: Workflow },
  { name: "Langfuse", url: "http://localhost:3001", icon: BrainCircuit },
  { name: "MinIO console", url: "http://localhost:9011", icon: HardDrive },
  { name: "Qdrant dashboard", url: "http://localhost:6333/dashboard", icon: Radar },
];

function State({ ok, loading }: { ok?: boolean; loading?: boolean }) {
  if (loading) return <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground"><Loader2 className="h-3.5 w-3.5 animate-spin" /> Checking</span>;
  return ok ? (
    <span className="inline-flex items-center gap-1.5 text-xs font-medium"><CircleCheck className="h-4 w-4" style={{ color: "var(--status-good)" }} /> Operational</span>
  ) : (
    <span className="inline-flex items-center gap-1.5 text-xs font-medium"><CircleX className="h-4 w-4" style={{ color: "var(--status-critical)" }} /> Unavailable</span>
  );
}

export default function SystemPage() {
  const h = useHealth(15_000);
  const loading = h.state === "loading";
  const checks = h.state === "ready" ? h.health.checks : null;
  const health = h.state === "ready" ? h.health : null;

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader eyebrow="Governance" title="System health" description="Live status of the platform's services (refreshes every 15 seconds)." />

      {h.state === "offline" && (
        <Card className="mb-4 border-red-500/30">
          <CardContent className="flex items-center gap-3 p-4 text-sm">
            <CircleX className="h-5 w-5" style={{ color: "var(--status-critical)" }} />
            <span><span className="font-medium">API unreachable</span> <span className="text-muted-foreground">({API_URL}): {h.error}</span></span>
          </CardContent>
        </Card>
      )}

      <div className="grid gap-4 md:grid-cols-2">
        <Card className="md:col-span-2">
          <CardContent className="flex flex-wrap items-center gap-5 p-6">
            <span className="grid h-14 w-14 place-items-center rounded-2xl bg-gradient-to-br from-indigo-500 to-violet-600 text-white shadow-lg">
              <BrainCircuit className="h-7 w-7" />
            </span>
            <div className="min-w-0 flex-1">
              <div className="text-sm text-muted-foreground">AI model · Claude via the Anthropic API (server-side key)</div>
              <div className="text-xl font-semibold">{checks?.llm.display_name ?? checks?.llm.configured ?? "—"}</div>
              {checks?.llm.allowed && (
                <div className="mt-2 flex flex-wrap items-center gap-1">
                  <span className="text-xs text-muted-foreground">Allowed for users:</span>
                  {checks.llm.allowed.map((m) => <Badge key={m} variant="glass" className="font-mono">{m}</Badge>)}
                </div>
              )}
              {checks?.llm.error && <div className="mt-1 text-xs text-muted-foreground">{checks.llm.error}</div>}
              {health?.env && (
                <div className="mt-1 text-xs text-muted-foreground">
                  Environment: {health.env} · sign-in {health.auth ? "required (Keycloak)" : "disabled (development user)"}
                </div>
              )}
            </div>
            <State ok={checks?.llm.ok} loading={loading} />
          </CardContent>
        </Card>
        {SERVICES.map(({ key, name, role, icon: Icon }) => (
          <Card key={key}>
            <CardContent className="flex items-center gap-4 p-5">
              <span className="grid h-10 w-10 place-items-center rounded-xl bg-primary/10 text-primary"><Icon className="h-5 w-5" /></span>
              <div className="min-w-0 flex-1">
                <div className="font-medium">{name}</div>
                <div className="text-xs text-muted-foreground">{role}</div>
              </div>
              <State ok={checks?.[key]} loading={loading} />
            </CardContent>
          </Card>
        ))}
      </div>

      <Card className="mt-6">
        <CardHeader>
          <CardTitle className="text-base">Service consoles</CardTitle>
          <CardDescription>Admin UIs for the platform components (local docker-compose ports)</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {CONSOLES.map(({ name, url, icon: Icon }) => (
            <a key={name} href={url} target="_blank" rel="noreferrer" className="glass-subtle glass-hover flex items-center gap-3 rounded-xl p-3 text-sm">
              <Icon className="h-4 w-4 text-primary" />
              <span className="flex-1 font-medium">{name}</span>
              <ExternalLink className="h-3.5 w-3.5 text-muted-foreground" />
            </a>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}
