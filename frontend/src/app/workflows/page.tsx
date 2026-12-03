"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Loader2, Plus, Trash2, X, Zap } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, NativeSelect } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { PageHeader } from "@/components/page-header";
import { api, type Action, type Condition, type WorkflowRule, type WorkflowRun } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDate, titleCase } from "@/lib/utils";

interface Meta {
  operators: string[];
  actions: string[];
  triggers: string[];
  fields: string[];
}

const ACTION_PARAM: Record<string, { key: string; placeholder: string }[]> = {
  add_tag: [{ key: "tag", placeholder: "tag name" }],
  set_review_status: [{ key: "status", placeholder: "needs_review | escalated | approved | archived" }],
  request_approval: [{ key: "chain", placeholder: "analyst,admin" }, { key: "due_hours", placeholder: "due in hours, e.g. 48" }],
  notify: [{ key: "channel", placeholder: "slack | teams" }, { key: "message", placeholder: "{filename} is {risk_level} risk ({rule})" }],
  webhook_n8n: [{ key: "path", placeholder: "n8n webhook path, e.g. docintel-events" }],
  webhook: [{ key: "url", placeholder: "https://hooks.example.com/…" }],
  export_webhook: [{ key: "url", placeholder: "https://erp.example.com/api/invoices" }, { key: "auth_header", placeholder: "Authorization header (optional)" }],
  redact_pii: [],
  custom_extraction: [],
};

function describe(c: Condition) {
  return `${c.field} ${c.op}${c.op === "exists" ? "" : ` ${Array.isArray(c.value) ? c.value.join(", ") : String(c.value)}`}`;
}

function RuleEditor({ meta, onSaved, onCancel }: { meta: Meta; onSaved: () => void; onCancel: () => void }) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [trigger, setTrigger] = useState("document.analyzed");
  const [match, setMatch] = useState<"all" | "any">("all");
  const [conditions, setConditions] = useState<Condition[]>([{ field: "risk_level", op: "eq", value: "high" }]);
  const [actions, setActions] = useState<Action[]>([{ type: "add_tag", params: { tag: "" } }]);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function save() {
    setBusy(true);
    setErr(null);
    const parsed = conditions.map((c) => {
      const raw = String(c.value ?? "");
      const num = Number(raw);
      return { ...c, value: c.op === "in" ? raw.split(",").map((s) => s.trim()) : raw !== "" && !isNaN(num) ? num : raw };
    });
    try {
      await api("/api/workflows/rules", {
        method: "POST",
        body: JSON.stringify({ name, description, trigger, match, conditions: parsed, actions, enabled: true }),
      });
      onSaved();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="mb-6">
      <CardHeader>
        <CardTitle className="text-base">New automation rule</CardTitle>
        <CardDescription>When a document matches the conditions, the actions run (LangGraph engine; external steps via n8n).</CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="space-y-1.5">
            <Label>Name</Label>
            <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Route NDAs to legal" />
          </div>
          <div className="space-y-1.5">
            <Label>Trigger</Label>
            <NativeSelect className="w-full" value={trigger} onChange={(e) => setTrigger(e.target.value)}>
              {meta.triggers.map((t) => <option key={t}>{t}</option>)}
            </NativeSelect>
          </div>
          <div className="space-y-1.5 sm:col-span-2">
            <Label>Description</Label>
            <Input value={description} onChange={(e) => setDescription(e.target.value)} />
          </div>
        </div>

        <div className="space-y-2">
          <div className="flex items-center gap-2 text-sm font-medium">
            Conditions — match
            <NativeSelect className="h-7" value={match} onChange={(e) => setMatch(e.target.value as "all" | "any")}>
              <option value="all">all</option>
              <option value="any">any</option>
            </NativeSelect>
          </div>
          {conditions.map((c, i) => (
            <div key={i} className="flex flex-wrap gap-2">
              <Input list="wf-fields" className="w-56" value={c.field} onChange={(e) => setConditions(conditions.map((x, j) => (j === i ? { ...x, field: e.target.value } : x)))} />
              <NativeSelect value={c.op} onChange={(e) => setConditions(conditions.map((x, j) => (j === i ? { ...x, op: e.target.value } : x)))}>
                {meta.operators.map((o) => <option key={o}>{o}</option>)}
              </NativeSelect>
              {c.op !== "exists" && (
                <Input className="min-w-40 flex-1" placeholder={c.op === "in" ? "comma, separated" : "value"} value={String(c.value ?? "")} onChange={(e) => setConditions(conditions.map((x, j) => (j === i ? { ...x, value: e.target.value } : x)))} />
              )}
              <Button variant="ghost" size="icon" onClick={() => setConditions(conditions.filter((_, j) => j !== i))} aria-label="Remove condition"><X /></Button>
            </div>
          ))}
          <datalist id="wf-fields">{meta.fields.map((f) => <option key={f} value={f} />)}</datalist>
          <Button variant="outline" size="sm" onClick={() => setConditions([...conditions, { field: "doc_type", op: "eq", value: "" }])}><Plus /> Condition</Button>
        </div>

        <div className="space-y-2">
          <div className="text-sm font-medium">Actions</div>
          {actions.map((a, i) => {
            const params = ACTION_PARAM[a.type] ?? [];
            return (
              <div key={i} className="flex flex-wrap gap-2">
                <NativeSelect value={a.type} onChange={(e) => setActions(actions.map((x, j) => (j === i ? { type: e.target.value, params: {} } : x)))}>
                  {meta.actions.filter((t) => t !== "custom_extraction").map((t) => <option key={t} value={t}>{titleCase(t)}</option>)}
                </NativeSelect>
                {params.map((param) => (
                  <Input key={param.key} className="min-w-40 flex-1" placeholder={param.placeholder} aria-label={param.key} value={String(a.params[param.key] ?? "")} onChange={(e) => setActions(actions.map((x, j) => (j === i ? { ...x, params: { ...x.params, [param.key]: e.target.value } } : x)))} />
                ))}
                <Button variant="ghost" size="icon" onClick={() => setActions(actions.filter((_, j) => j !== i))} disabled={actions.length === 1} aria-label="Remove action"><X /></Button>
              </div>
            );
          })}
          <Button variant="outline" size="sm" onClick={() => setActions([...actions, { type: "webhook_n8n", params: { path: "docintel-events" } }])}><Plus /> Action</Button>
        </div>

        {err && <p className="text-sm text-destructive">{err}</p>}
        <div className="flex gap-2">
          <Button onClick={save} disabled={busy || !name}>{busy && <Loader2 className="animate-spin" />} Save rule</Button>
          <Button variant="ghost" onClick={onCancel}>Cancel</Button>
        </div>
      </CardContent>
    </Card>
  );
}

export default function WorkflowsPage() {
  const { can } = useAuth();
  const [rules, setRules] = useState<WorkflowRule[]>([]);
  const [runs, setRuns] = useState<WorkflowRun[]>([]);
  const [meta, setMeta] = useState<Meta | null>(null);
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [r, rs, m] = await Promise.all([
        api<WorkflowRule[]>("/api/workflows/rules"),
        api<WorkflowRun[]>("/api/workflows/runs?limit=50"),
        api<Meta>("/api/workflows/meta"),
      ]);
      setRules(r);
      setRuns(rs);
      setMeta(m);
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function toggle(rule: WorkflowRule) {
    const { id, created_by, created_at, ...body } = rule;
    void id; void created_by; void created_at;
    await api(`/api/workflows/rules/${rule.id}`, { method: "PUT", body: JSON.stringify({ ...body, enabled: !rule.enabled }) });
    load();
  }

  async function remove(id: string) {
    if (!confirm("Delete this rule?")) return;
    await api(`/api/workflows/rules/${id}`, { method: "DELETE" });
    load();
  }

  const manage = can("workflows:manage");

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader title="Workflow automation" description="Rules evaluated after every analysis; external steps handed to n8n">
        {manage && !editing && <Button onClick={() => setEditing(true)}><Plus /> New rule</Button>}
        <Button variant="outline" asChild><a href="http://localhost:5678" target="_blank" rel="noreferrer">Open n8n</a></Button>
      </PageHeader>
      {error && <p className="mb-4 text-sm text-destructive">{error}</p>}
      {editing && meta && <RuleEditor meta={meta} onSaved={() => { setEditing(false); load(); }} onCancel={() => setEditing(false)} />}

      <div className="grid gap-4 md:grid-cols-2">
        {rules.map((r) => (
          <Card key={r.id} className={r.enabled ? "" : "opacity-60"}>
            <CardHeader className="pb-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <CardTitle className="flex items-center gap-2 text-base"><Zap className="h-4 w-4 text-primary" /> {r.name}</CardTitle>
                  <CardDescription className="mt-1">{r.description}</CardDescription>
                </div>
                {manage && (
                  <div className="flex shrink-0 gap-1">
                    <Button size="sm" variant="outline" onClick={() => toggle(r)}>{r.enabled ? "Disable" : "Enable"}</Button>
                    <Button size="icon" variant="ghost" onClick={() => remove(r.id)} aria-label="Delete rule"><Trash2 /></Button>
                  </div>
                )}
              </div>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              <div><span className="text-muted-foreground">On </span><Badge variant="outline">{r.trigger}</Badge></div>
              <div>
                <span className="text-muted-foreground">If {r.match} of: </span>
                {r.conditions.map((c, i) => <Badge key={i} variant="secondary" className="mr-1 mt-1 font-mono">{describe(c)}</Badge>)}
              </div>
              <div>
                <span className="text-muted-foreground">Then: </span>
                {r.actions.map((a, i) => <Badge key={i} variant="info" className="mr-1 mt-1">{titleCase(a.type)}{Object.values(a.params)[0] ? `: ${String(Object.values(a.params)[0])}` : ""}</Badge>)}
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      <h2 className="mb-3 mt-8 text-lg font-semibold">Recent runs</h2>
      <Card>
        <Table>
          <TableHeader>
            <TableRow><TableHead>Rule</TableHead><TableHead>Document</TableHead><TableHead>Status</TableHead><TableHead>Actions</TableHead><TableHead>When</TableHead></TableRow>
          </TableHeader>
          <TableBody>
            {runs.length === 0 && <TableRow><TableCell colSpan={5} className="py-8 text-center text-muted-foreground">No runs yet</TableCell></TableRow>}
            {runs.map((r) => (
              <TableRow key={r.id}>
                <TableCell className="font-medium">{r.rule_name}</TableCell>
                <TableCell>{r.document_id ? <Link className="text-primary hover:underline" href={`/documents/${r.document_id}`}>{r.document_id.slice(0, 8)}</Link> : "—"}</TableCell>
                <TableCell><Badge variant={r.status === "success" ? "success" : "danger"}>{r.status}</Badge></TableCell>
                <TableCell className="text-xs">{r.results.map((x) => String(x.action)).join(", ")}</TableCell>
                <TableCell className="text-xs text-muted-foreground">{formatDate(r.created_at)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>
    </div>
  );
}
