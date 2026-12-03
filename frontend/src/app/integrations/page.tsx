"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Bell, Building2, Cloud, Copy, Database, Download, FolderInput, HardDrive, KeyRound, Loader2, Mail, Play, Plug, Plus, Send, ShieldCheck, Trash2,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, NativeSelect } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { EmptyState, PageHeader } from "@/components/page-header";
import { useToast } from "@/components/toaster";
import { API_URL, api, download, type ApiKeyItem, type ConnectorItem, type IntegrationSettings } from "@/lib/api";
import { formatDate, titleCase } from "@/lib/utils";

function useAction() {
  const toast = useToast();
  return async (fn: () => Promise<unknown>, ok: string, desc?: string) => {
    try {
      const r = await fn();
      toast({ kind: "success", title: ok, description: desc });
      return r;
    } catch (e) {
      toast({ kind: "error", title: "Something went wrong", description: (e as Error).message });
      return undefined;
    }
  };
}

function Field({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <div className="space-y-1.5">
      <Label>{label}</Label>
      {children}
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

function Code({ children }: { children: React.ReactNode }) {
  return <code className="rounded bg-foreground/[0.06] px-1.5 py-0.5 font-mono text-xs">{children}</code>;
}

// ----------------------------------------------------------------------------- notifications + Slack bot
function NotificationsTab() {
  const act = useAction();
  const [s, setS] = useState<IntegrationSettings | null>(null);
  const [form, setForm] = useState({ slack_webhook_url: "", teams_webhook_url: "", slack_signing_secret: "" });
  const load = useCallback(() => api<IntegrationSettings>("/api/integrations/settings").then(setS).catch(() => {}), []);
  useEffect(() => { load(); }, [load]);

  async function save() {
    const body = Object.fromEntries(Object.entries(form).filter(([, v]) => v.trim()));
    if (!Object.keys(body).length) return;
    await act(() => api("/api/integrations/settings", { method: "PUT", body: JSON.stringify(body) }), "Settings saved");
    setForm({ slack_webhook_url: "", teams_webhook_url: "", slack_signing_secret: "" });
    load();
  }
  const clear = (key: string) => act(() => api("/api/integrations/settings", { method: "PUT", body: JSON.stringify({ [key]: "" }) }), "Cleared").then(load);
  const v = s?.values ?? {};
  const status = (key: string) => v[key]?.configured
    ? <Badge variant="success">Configured · {v[key].preview}</Badge>
    : <Badge variant="secondary">Not configured</Badge>;

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base"><Bell className="h-4 w-4 text-primary" /> Slack &amp; Teams alerts</CardTitle>
          <CardDescription>Approval requests, decisions, overdue reminders and workflow “Notify” actions are posted here. Secrets are encrypted at rest.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <Field label="Slack incoming webhook URL" hint="Slack → Apps → Incoming Webhooks → Add to a channel.">
            <div className="flex items-center gap-2">{status("slack_webhook_url")}{v.slack_webhook_url?.configured && <Button size="sm" variant="ghost" onClick={() => clear("slack_webhook_url")}>Clear</Button>}</div>
            <Input placeholder="https://hooks.slack.com/services/…" value={form.slack_webhook_url} onChange={(e) => setForm({ ...form, slack_webhook_url: e.target.value })} />
          </Field>
          <Field label="Microsoft Teams webhook URL" hint="Teams channel → Workflows → “Post to a channel when a webhook request is received”.">
            <div className="flex items-center gap-2">{status("teams_webhook_url")}{v.teams_webhook_url?.configured && <Button size="sm" variant="ghost" onClick={() => clear("teams_webhook_url")}>Clear</Button>}</div>
            <Input placeholder="https://…logic.azure.com/workflows/…" value={form.teams_webhook_url} onChange={(e) => setForm({ ...form, teams_webhook_url: e.target.value })} />
          </Field>
          <div className="flex flex-wrap gap-2">
            <Button onClick={save}>Save</Button>
            <Button variant="secondary" onClick={() => act(() => api("/api/integrations/notify/test", { method: "POST", body: JSON.stringify({ channel: "slack" }) }), "Test sent to Slack")}><Send /> Test Slack</Button>
            <Button variant="secondary" onClick={() => act(() => api("/api/integrations/notify/test", { method: "POST", body: JSON.stringify({ channel: "teams" }) }), "Test sent to Teams")}><Send /> Test Teams</Button>
          </div>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Slack bot: ask DocIntel from Slack</CardTitle>
          <CardDescription>Users type <Code>/docintel which contracts auto-renew?</Code> and get a cited answer in the channel.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4 text-sm">
          <ol className="list-decimal space-y-2 pl-5">
            <li>Create a Slack app at <Code>api.slack.com/apps</Code> → <b>Slash Commands</b> → <Code>/docintel</Code>.</li>
            <li>Request URL: <Code>{(s?.public_base_url?.replace(":3000", ":8000") ?? API_URL) + (s?.slack_command_url ?? "/api/integrations/slack/command")}</Code> — it must be reachable from the internet (e.g. through a tunnel or reverse proxy).</li>
            <li>Copy <b>Basic Information → Signing Secret</b> below so DocIntel can verify requests really come from Slack.</li>
          </ol>
          <Field label="Slack signing secret">
            <div>{status("slack_signing_secret")}</div>
            <Input type="password" placeholder="Paste signing secret" value={form.slack_signing_secret} onChange={(e) => setForm({ ...form, slack_signing_secret: e.target.value })} />
          </Field>
          <Button onClick={save}>Save secret</Button>
        </CardContent>
      </Card>
    </div>
  );
}

// ----------------------------------------------------------------------------- API keys
function ApiKeysTab() {
  const act = useAction();
  const [keys, setKeys] = useState<ApiKeyItem[]>([]);
  const [name, setName] = useState("");
  const [role, setRole] = useState("viewer");
  const [created, setCreated] = useState<string | null>(null);
  const load = useCallback(() => api<ApiKeyItem[]>("/api/integrations/api-keys").then(setKeys).catch(() => {}), []);
  useEffect(() => { load(); }, [load]);

  async function create() {
    const roles = role === "admin" ? ["admin", "analyst", "viewer"] : role === "analyst" ? ["analyst", "viewer"] : ["viewer"];
    const r = (await act(() => api<{ key: string }>("/api/integrations/api-keys", { method: "POST", body: JSON.stringify({ name, roles }) }), "API key created")) as { key: string } | undefined;
    if (r) { setCreated(r.key); setName(""); load(); }
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base"><KeyRound className="h-4 w-4 text-primary" /> Public REST API</CardTitle>
          <CardDescription>
            Other systems call DocIntel with <Code>X-API-Key: dik_…</Code>. Endpoints and schemas: <a className="text-primary hover:underline" href={`${API_URL}/docs`} target="_blank" rel="noreferrer">{API_URL}/docs</a>.
            Keys are stored hashed and can never exceed your own roles.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap gap-2">
            <Input className="w-64" placeholder="Key name, e.g. ERP sync" value={name} onChange={(e) => setName(e.target.value)} />
            <NativeSelect value={role} onChange={(e) => setRole(e.target.value)} aria-label="Key role">
              <option value="viewer">Viewer — read &amp; search</option>
              <option value="analyst">Analyst — upload, extract, run workflows</option>
              <option value="admin">Admin — everything</option>
            </NativeSelect>
            <Button onClick={create} disabled={name.trim().length < 2}><Plus /> Create key</Button>
          </div>
          {created && (
            <div className="space-y-2 rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-sm">
              <div className="font-medium">Copy this key now — it won&apos;t be shown again.</div>
              <div className="flex items-center gap-2">
                <code className="flex-1 break-all rounded bg-background/60 px-2 py-1 font-mono text-xs">{created}</code>
                <Button size="sm" variant="secondary" onClick={() => navigator.clipboard.writeText(created)}><Copy /> Copy</Button>
              </div>
              <pre className="overflow-x-auto rounded bg-background/60 p-2 font-mono text-xs">{`curl -H "X-API-Key: ${created}" ${API_URL}/api/documents?limit=5`}</pre>
            </div>
          )}
        </CardContent>
      </Card>
      <Card>
        <Table>
          <TableHeader><TableRow><TableHead>Name</TableHead><TableHead>Key</TableHead><TableHead>Roles</TableHead><TableHead>Last used</TableHead><TableHead>Status</TableHead><TableHead /></TableRow></TableHeader>
          <TableBody>
            {keys.length === 0 && <TableRow><TableCell colSpan={6} className="py-8 text-center text-muted-foreground">No API keys yet</TableCell></TableRow>}
            {keys.map((k) => (
              <TableRow key={k.id}>
                <TableCell className="font-medium">{k.name}<div className="text-xs text-muted-foreground">by {k.created_by} · {formatDate(k.created_at)}</div></TableCell>
                <TableCell className="font-mono text-xs">{k.prefix}…</TableCell>
                <TableCell className="text-xs">{k.roles.join(", ")}</TableCell>
                <TableCell className="text-xs text-muted-foreground">{k.last_used_at ? formatDate(k.last_used_at) : "Never"}</TableCell>
                <TableCell>{k.revoked ? <Badge variant="secondary">Revoked</Badge> : <Badge variant="success">Active</Badge>}</TableCell>
                <TableCell>{!k.revoked && <Button size="sm" variant="ghost" onClick={() => confirm(`Revoke “${k.name}”? Apps using it will stop working.`) && act(() => api(`/api/integrations/api-keys/${k.id}`, { method: "DELETE" }), "Key revoked").then(load)}>Revoke</Button>}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>
    </div>
  );
}

// ----------------------------------------------------------------------------- connectors
const KIND_FIELDS: Record<string, { key: string; label: string; placeholder?: string; secret?: boolean }[]> = {
  s3: [
    { key: "endpoint", label: "Endpoint", placeholder: "s3.amazonaws.com or https://<account>.r2.cloudflarestorage.com" },
    { key: "bucket", label: "Bucket", placeholder: "incoming-documents" },
    { key: "prefix", label: "Folder prefix (optional)", placeholder: "invoices/" },
    { key: "region", label: "Region (optional)", placeholder: "eu-west-1" },
    { key: "access_key", label: "Access key" },
    { key: "secret_key", label: "Secret key", secret: true },
  ],
  imap: [
    { key: "host", label: "IMAP host", placeholder: "imap.gmail.com" },
    { key: "port", label: "Port (optional)", placeholder: "993" },
    { key: "username", label: "Username", placeholder: "invoices@company.com" },
    { key: "password", label: "Password / app password", secret: true },
    { key: "folder", label: "Folder (optional)", placeholder: "INBOX" },
  ],
  folder: [{ key: "path", label: "Folder inside ./inbox", placeholder: "scanner" }],
  gdrive: [
    { key: "folder_id", label: "Drive folder ID", placeholder: "the part after /folders/ in the folder's URL" },
    { key: "service_account_json", label: "Service-account key (JSON)", placeholder: "paste the whole .json key file", secret: true },
  ],
  m365: [
    { key: "tenant_id", label: "Directory (tenant) ID", placeholder: "Entra ID → App registrations → Overview" },
    { key: "client_id", label: "Application (client) ID" },
    { key: "client_secret", label: "Client secret", secret: true },
    { key: "site", label: "SharePoint site (or leave empty)", placeholder: "contoso.sharepoint.com/sites/Finance" },
    { key: "user", label: "…or OneDrive owner", placeholder: "ana@contoso.com" },
    { key: "folder_path", label: "Folder (optional)", placeholder: "Invoices/2026" },
  ],
};
const KIND_META = {
  s3: { label: "S3 bucket", icon: Database, help: "AWS S3, MinIO, Cloudflare R2, Wasabi… New objects are ingested." },
  imap: { label: "Email inbox (IMAP)", icon: Mail, help: "Attachments of unread emails are ingested; the email is then marked read." },
  folder: { label: "Watched folder", icon: FolderInput, help: "Files dropped in ./inbox/<folder> are ingested and moved to processed/." },
  gdrive: { label: "Google Drive", icon: HardDrive, help: "New and changed files in a Drive folder are ingested (Docs, Sheets and Slides as PDF). Share the folder with the service account's email; read-only access." },
  m365: { label: "SharePoint / OneDrive", icon: Building2, help: "Files in a SharePoint library or OneDrive folder, via Microsoft Graph. The app registration needs the Files.Read.All or Sites.Selected application permission." },
};

function ConnectorsTab() {
  const act = useAction();
  const [items, setItems] = useState<ConnectorItem[]>([]);
  const [kind, setKind] = useState<keyof typeof KIND_META>("imap");
  const [name, setName] = useState("");
  const [cfg, setCfg] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const load = useCallback(() => api<ConnectorItem[]>("/api/integrations/connectors").then(setItems).catch(() => {}), []);
  useEffect(() => { load(); }, [load]);

  async function create() {
    const r = await act(() => api("/api/integrations/connectors", { method: "POST", body: JSON.stringify({ name, kind, config: cfg, enabled: true }) }), "Connector added", "It runs every few minutes; use “Run now” to start immediately.");
    if (r) { setName(""); setCfg({}); load(); }
  }
  async function test(c: ConnectorItem) {
    setBusy(c.id);
    const r = (await act(() => api<{ found: number; status: string; errors: string[] }>(`/api/integrations/connectors/${c.id}/test`, { method: "POST" }), "Connection checked")) as { found: number; status: string; errors: string[] } | undefined;
    setBusy(null);
    if (r) alert(r.status === "ok" ? `Connected. ${r.found} new item(s) waiting.` : `Connection failed: ${r.errors.join("; ")}`);
  }
  const toggle = (c: ConnectorItem) => act(() => api(`/api/integrations/connectors/${c.id}`, { method: "PUT", body: JSON.stringify({ name: c.name, kind: c.kind, config: c.config, enabled: !c.enabled }) }), c.enabled ? "Paused" : "Enabled").then(load);

  return (
    <div className="grid gap-4 lg:grid-cols-[2fr_3fr]">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base"><Plug className="h-4 w-4 text-primary" /> Add a connector</CardTitle>
          <CardDescription>{KIND_META[kind].help} Passwords and keys are encrypted at rest.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="grid grid-cols-3 gap-2">
            {(Object.keys(KIND_META) as (keyof typeof KIND_META)[]).map((k) => {
              const M = KIND_META[k];
              return (
                <button key={k} onClick={() => { setKind(k); setCfg({}); }}
                  className={`glass-subtle flex flex-col items-center gap-1.5 rounded-xl p-3 text-xs ${kind === k ? "ring-2 ring-primary" : ""}`}>
                  <M.icon className="h-5 w-5 text-primary" />{M.label}
                </button>
              );
            })}
          </div>
          <Field label="Name"><Input placeholder="e.g. AP mailbox" value={name} onChange={(e) => setName(e.target.value)} /></Field>
          {KIND_FIELDS[kind].map((f) => (
            <Field key={f.key} label={f.label}>
              <Input type={f.secret ? "password" : "text"} placeholder={f.placeholder} value={cfg[f.key] ?? ""} onChange={(e) => setCfg({ ...cfg, [f.key]: e.target.value })} />
            </Field>
          ))}
          <Button onClick={create} disabled={name.trim().length < 2}><Plus /> Add connector</Button>
        </CardContent>
      </Card>
      <div className="space-y-3">
        {items.length === 0 && <Card><EmptyState icon={Plug} title="No connectors yet" description="Pull documents automatically from a mailbox, a bucket or a folder." /></Card>}
        {items.map((c) => {
          const M = KIND_META[c.kind];
          return (
            <Card key={c.id}>
              <CardContent className="space-y-2 p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <M.icon className="h-4 w-4 text-primary" />
                  <span className="font-medium">{c.name}</span>
                  <Badge variant="secondary">{M.label}</Badge>
                  <Badge variant={c.last_status === "ok" ? "success" : c.last_status === "error" ? "danger" : "secondary"}>{c.last_status === "never" ? "Not run yet" : titleCase(c.last_status)}</Badge>
                  {!c.enabled && <Badge variant="warning">Paused</Badge>}
                  <span className="ml-auto text-xs text-muted-foreground">{c.items_ingested} ingested{c.last_run_at ? ` · last run ${formatDate(c.last_run_at)}` : ""}</span>
                </div>
                <div className="text-xs text-muted-foreground">{Object.entries(c.config).filter(([, v]) => v).map(([k, v]) => `${k}: ${v}`).join(" · ")}</div>
                {c.last_error && <div className="text-xs text-destructive">{c.last_error}</div>}
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant="secondary" disabled={busy === c.id} onClick={() => test(c)}>{busy === c.id ? <Loader2 className="animate-spin" /> : <ShieldCheck />} Test</Button>
                  <Button size="sm" variant="secondary" onClick={() => act(() => api(`/api/integrations/connectors/${c.id}/run`, { method: "POST" }), "Run queued").then(() => setTimeout(load, 4000))}><Play /> Run now</Button>
                  <Button size="sm" variant="ghost" onClick={() => toggle(c)}>{c.enabled ? "Pause" : "Enable"}</Button>
                  <Button size="sm" variant="ghost" onClick={() => confirm(`Delete connector “${c.name}”? Documents it already ingested stay.`) && act(() => api(`/api/integrations/connectors/${c.id}`, { method: "DELETE" }), "Connector deleted").then(load)} aria-label="Delete connector"><Trash2 /></Button>
                </div>
              </CardContent>
            </Card>
          );
        })}
      </div>
    </div>
  );
}

// ----------------------------------------------------------------------------- exports
function ExportsTab() {
  const act = useAction();
  const types = ["invoice", "contract", "receipt", "purchase_order", "resume"];
  const stamp = new Date().toISOString().slice(0, 10);
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base"><Download className="h-4 w-4 text-primary" /> Spreadsheet export (CSV)</CardTitle>
          <CardDescription>Every extracted field as a column — opens in Excel and imports into Tally, QuickBooks, SAP or a CRM.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2">
          <Button onClick={() => act(() => download("/api/integrations/exports/extracted.csv", `docintel-all-${stamp}.csv`), "Download started")}><Download /> All documents</Button>
          {types.map((t) => (
            <Button key={t} variant="secondary" onClick={() => act(() => download(`/api/integrations/exports/extracted.csv?doc_type=${t}`, `docintel-${t}-${stamp}.csv`), "Download started")}>{titleCase(t)}s</Button>
          ))}
          <Button variant="secondary" onClick={() => act(() => download("/api/integrations/exports/extracted.csv?review_status=approved", `docintel-approved-${stamp}.csv`), "Download started")}>Approved only</Button>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Push to ERP / CRM automatically</CardTitle>
          <CardDescription>Three options, from simplest to most flexible.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-3 text-sm">
          <p><b>1. Workflow action.</b> In <a href="/workflows" className="text-primary hover:underline">Workflows</a>, add an <Code>Export Webhook</Code> action with your system&apos;s HTTPS endpoint — matching documents are POSTed with all extracted fields and tables.</p>
          <p><b>2. n8n.</b> Send events to n8n (<Code>Webhook N8n</Code> action) and use its QuickBooks, Salesforce, HubSpot, SAP or Google Sheets nodes.</p>
          <p><b>3. Pull via API.</b> <Code>GET /api/integrations/exports/extracted.json?doc_type=invoice</Code> with an API key.</p>
        </CardContent>
      </Card>
    </div>
  );
}

function CloudTab() {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base"><Cloud className="h-4 w-4 text-primary" /> Google Drive, OneDrive &amp; SharePoint</CardTitle>
        <CardDescription>These need OAuth apps, which n8n already manages — so cloud drives sync through n8n into DocIntel&apos;s ingestion webhook.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        <ol className="list-decimal space-y-2 pl-5">
          <li>Open <a href="http://localhost:5678" target="_blank" rel="noreferrer" className="text-primary hover:underline">n8n</a> → <b>Import from file</b> → <Code>infra/n8n/google-drive-to-docintel.json</Code>.</li>
          <li>Add your Google credential to both Drive nodes and choose the folder to watch.</li>
          <li>Activate the workflow. New files are sent to <Code>/api/ingest/webhook</Code> with the service key and processed like uploads.</li>
          <li>For OneDrive or SharePoint, swap the two Drive nodes for n8n&apos;s Microsoft OneDrive / SharePoint nodes — the HTTP step stays the same.</li>
        </ol>
        <p className="text-muted-foreground">S3-compatible buckets (including Cloudflare R2 and MinIO) and email inboxes don&apos;t need n8n — use the Connectors tab.</p>
      </CardContent>
    </Card>
  );
}

export default function IntegrationsPage() {
  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader eyebrow="Admin" title="Integrations" description="Connect DocIntel to chat tools, email, storage, other apps and your ERP/CRM." />
      <Tabs defaultValue="notifications">
        <TabsList>
          <TabsTrigger value="notifications"><Bell /> Slack &amp; Teams</TabsTrigger>
          <TabsTrigger value="connectors"><Plug /> Connectors</TabsTrigger>
          <TabsTrigger value="cloud"><Cloud /> Cloud drives</TabsTrigger>
          <TabsTrigger value="exports"><Download /> ERP / CRM export</TabsTrigger>
          <TabsTrigger value="keys"><KeyRound /> API keys</TabsTrigger>
        </TabsList>
        <TabsContent value="notifications"><NotificationsTab /></TabsContent>
        <TabsContent value="connectors"><ConnectorsTab /></TabsContent>
        <TabsContent value="cloud"><CloudTab /></TabsContent>
        <TabsContent value="exports"><ExportsTab /></TabsContent>
        <TabsContent value="keys"><ApiKeysTab /></TabsContent>
      </Tabs>
    </div>
  );
}
