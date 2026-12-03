"use client";

import { useCallback, useEffect, useState } from "react";
import { FileType2, Pencil, Plus, Trash2, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, NativeSelect, Textarea } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { EmptyState, PageHeader } from "@/components/page-header";
import { useToast } from "@/components/toaster";
import { api, type DocType, type FieldSpec } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { titleCase } from "@/lib/utils";

const FIELD_TYPES: FieldSpec["type"][] = ["string", "number", "date", "boolean", "list"];
const TYPE_LABEL: Record<FieldSpec["type"], string> = { string: "Text", number: "Number", date: "Date", boolean: "Yes / No", list: "List" };

interface Draft {
  id?: string;
  name: string;
  description: string;
  keywords: string;
  fields: FieldSpec[];
  enabled: boolean;
}
const EMPTY: Draft = { name: "", description: "", keywords: "", fields: [{ name: "", description: "", type: "string" }], enabled: true };

const EXAMPLES: Draft[] = [
  {
    name: "Bill of lading", description: "Shipping document issued by a carrier for goods in transit.", keywords: "bill of lading, B/L, shipper, consignee, vessel", enabled: true,
    fields: [
      { name: "bl_number", description: "Bill of lading number", type: "string" },
      { name: "shipper", description: "Shipper company name", type: "string" },
      { name: "consignee", description: "Consignee company name", type: "string" },
      { name: "port_of_loading", description: "Port where goods were loaded", type: "string" },
      { name: "port_of_discharge", description: "Destination port", type: "string" },
      { name: "ship_date", description: "Date shipped on board", type: "date" },
      { name: "gross_weight_kg", description: "Total gross weight in kilograms", type: "number" },
    ],
  },
  {
    name: "Medical lab report", description: "Pathology or blood test results.", keywords: "lab report, specimen, reference range, haemoglobin, pathology", enabled: true,
    fields: [
      { name: "patient_name", description: "Patient full name", type: "string" },
      { name: "collected_on", description: "Sample collection date", type: "date" },
      { name: "lab_name", description: "Laboratory name", type: "string" },
      { name: "abnormal_results", description: "Test names flagged high or low", type: "list" },
      { name: "doctor", description: "Referring doctor", type: "string" },
    ],
  },
];

function Editor({ draft, onCancel, onSaved }: { draft: Draft; onCancel: () => void; onSaved: () => void }) {
  const toast = useToast();
  const [d, setD] = useState<Draft>(draft);
  const [busy, setBusy] = useState(false);
  useEffect(() => setD(draft), [draft]);

  const setField = (i: number, patch: Partial<FieldSpec>) => setD({ ...d, fields: d.fields.map((f, j) => (j === i ? { ...f, ...patch } : f)) });
  const valid = d.name.trim().length >= 2 && d.fields.some((f) => f.name.trim());

  async function save() {
    setBusy(true);
    const body = {
      name: d.name.trim(), description: d.description.trim(), enabled: d.enabled,
      keywords: d.keywords.split(",").map((k) => k.trim()).filter(Boolean),
      fields: d.fields.filter((f) => f.name.trim()).map((f) => ({ ...f, name: f.name.trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "") })),
    };
    try {
      await api(d.id ? `/api/document-types/${d.id}` : "/api/document-types", { method: d.id ? "PUT" : "POST", body: JSON.stringify(body) });
      toast({ kind: "success", title: d.id ? "Document type updated" : "Document type created", description: "New uploads are classified and extracted with it. Use “Re-analyze” on older documents." });
      onSaved();
    } catch (e) {
      toast({ kind: "error", title: "Couldn't save", description: (e as Error).message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{d.id ? `Edit “${draft.name}”` : "New document type"}</CardTitle>
        <CardDescription>The classifier learns the type from its name, description and keywords; the extractor fills the fields you list.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="space-y-1.5"><Label htmlFor="dt-name">Name</Label><Input id="dt-name" placeholder="e.g. Bill of lading" value={d.name} disabled={!!d.id} onChange={(e) => setD({ ...d, name: e.target.value })} /></div>
          <div className="space-y-1.5"><Label htmlFor="dt-kw">Keywords (comma separated)</Label><Input id="dt-kw" placeholder="words that often appear in it" value={d.keywords} onChange={(e) => setD({ ...d, keywords: e.target.value })} /></div>
        </div>
        <div className="space-y-1.5"><Label htmlFor="dt-desc">Description</Label><Textarea id="dt-desc" rows={2} placeholder="What is this document and who sends it?" value={d.description} onChange={(e) => setD({ ...d, description: e.target.value })} /></div>
        <div className="space-y-2">
          <Label>Fields to extract</Label>
          {d.fields.map((f, i) => (
            <div key={i} className="grid grid-cols-[1fr_1.6fr_auto_auto] items-center gap-2">
              <Input aria-label="Field name" placeholder="field_name" className="font-mono text-xs" value={f.name} onChange={(e) => setField(i, { name: e.target.value })} />
              <Input aria-label="Field description" placeholder="What should be extracted" value={f.description} onChange={(e) => setField(i, { description: e.target.value })} />
              <NativeSelect aria-label="Field type" value={f.type} onChange={(e) => setField(i, { type: e.target.value as FieldSpec["type"] })}>
                {FIELD_TYPES.map((t) => <option key={t} value={t}>{TYPE_LABEL[t]}</option>)}
              </NativeSelect>
              <Button size="icon" variant="ghost" aria-label="Remove field" disabled={d.fields.length === 1} onClick={() => setD({ ...d, fields: d.fields.filter((_, j) => j !== i) })}><X /></Button>
            </div>
          ))}
          <Button size="sm" variant="secondary" disabled={d.fields.length >= 40} onClick={() => setD({ ...d, fields: [...d.fields, { name: "", description: "", type: "string" }] })}><Plus /> Add field</Button>
        </div>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={d.enabled} onChange={(e) => setD({ ...d, enabled: e.target.checked })} /> Enabled — use this type when classifying new documents</label>
        <div className="flex gap-2">
          <Button onClick={save} disabled={!valid || busy}>{d.id ? "Save changes" : "Create type"}</Button>
          <Button variant="ghost" onClick={onCancel}>Cancel</Button>
        </div>
      </CardContent>
    </Card>
  );
}

export default function DocumentTypesPage() {
  const toast = useToast();
  const { can } = useAuth();
  const [types, setTypes] = useState<DocType[]>([]);
  const [builtin, setBuiltin] = useState<string[]>([]);
  const [editing, setEditing] = useState<Draft | null>(null);
  const manage = can("doctypes:manage");

  const load = useCallback(() => {
    api<DocType[]>("/api/document-types").then(setTypes).catch(() => {});
    api<string[]>("/api/document-types/builtin").then(setBuiltin).catch(() => {});
  }, []);
  useEffect(load, [load]);

  async function remove(t: DocType) {
    if (!confirm(`Delete “${t.name}”? Documents already classified as it keep their data.`)) return;
    try {
      await api(`/api/document-types/${t.id}`, { method: "DELETE" });
      toast({ kind: "success", title: "Document type deleted" });
      load();
    } catch (e) {
      toast({ kind: "error", title: "Delete failed", description: (e as Error).message });
    }
  }
  async function toggle(t: DocType) {
    await api(`/api/document-types/${t.id}`, { method: "PUT", body: JSON.stringify({ ...t, enabled: !t.enabled }) }).catch(() => {});
    load();
  }
  const toDraft = (t: DocType): Draft => ({ id: t.id, name: t.name, description: t.description, keywords: t.keywords.join(", "), fields: t.fields, enabled: t.enabled });

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader eyebrow="Admin" title="Document types"
        description="Teach DocIntel new kinds of documents without code: name the type, list the fields, and the classifier and extractor pick it up on the next upload.">
        {manage && !editing && <Button onClick={() => setEditing(EMPTY)}><Plus /> New type</Button>}
      </PageHeader>

      {editing && <div className="mb-6"><Editor draft={editing} onCancel={() => setEditing(null)} onSaved={() => { setEditing(null); load(); }} /></div>}

      <div className="space-y-3">
        {types.length === 0 && !editing && (
          <Card>
            <EmptyState icon={FileType2} title="No custom document types yet" description="Start from scratch or from an example.">
              {manage && (
                <div className="flex flex-wrap justify-center gap-2">
                  <Button onClick={() => setEditing(EMPTY)}><Plus /> New type</Button>
                  {EXAMPLES.map((ex) => <Button key={ex.name} variant="secondary" onClick={() => setEditing(ex)}>Use “{ex.name}” example</Button>)}
                </div>
              )}
            </EmptyState>
          </Card>
        )}
        {types.map((t) => (
          <Card key={t.id}>
            <CardContent className="space-y-3 p-4">
              <div className="flex flex-wrap items-center gap-2">
                <FileType2 className="h-4 w-4 text-primary" />
                <span className="font-medium">{t.name}</span>
                <code className="rounded bg-foreground/[0.06] px-1.5 py-0.5 font-mono text-xs">{t.key}</code>
                {t.enabled ? <Badge variant="success">Enabled</Badge> : <Badge variant="secondary">Disabled</Badge>}
                {manage && (
                  <div className="ml-auto flex gap-1">
                    <Button size="sm" variant="ghost" onClick={() => toggle(t)}>{t.enabled ? "Disable" : "Enable"}</Button>
                    <Button size="sm" variant="ghost" onClick={() => setEditing(toDraft(t))}><Pencil /> Edit</Button>
                    <Button size="icon" variant="ghost" aria-label={`Delete ${t.name}`} onClick={() => remove(t)}><Trash2 /></Button>
                  </div>
                )}
              </div>
              {t.description && <p className="text-sm text-muted-foreground">{t.description}</p>}
              <div className="flex flex-wrap gap-1.5">
                {t.fields.map((f) => (
                  <span key={f.name} className="glass-subtle rounded-full px-2.5 py-1 text-xs" title={f.description}>
                    <span className="font-mono">{f.name}</span> <span className="text-muted-foreground">· {TYPE_LABEL[f.type]}</span>
                  </span>
                ))}
              </div>
              {t.keywords.length > 0 && <div className="text-xs text-muted-foreground">Keywords: {t.keywords.join(", ")}</div>}
            </CardContent>
          </Card>
        ))}
      </div>

      <Card className="mt-6">
        <CardHeader>
          <CardTitle className="text-base">Built-in types</CardTitle>
          <CardDescription>Always available. Custom type names can&apos;t reuse these.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-1.5">
          {builtin.map((b) => <Badge key={b} variant="secondary">{titleCase(b)}</Badge>)}
        </CardContent>
      </Card>
    </div>
  );
}
