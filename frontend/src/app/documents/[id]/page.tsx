"use client";

import { useCallback, useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import {
  AlertTriangle, Bot, CheckCircle2, ClipboardCheck, Database, Download, Eye, FileJson, FileText, ListChecks, Loader2, Pencil, Plus,
  Lock, RefreshCw, ScanText, ShieldAlert, Sparkles, TextSearch, Trash2, Users, Workflow, X,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, NativeSelect } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ChatPanel } from "@/components/chat-panel";
import { DocumentViewer, type ViewerTarget } from "@/components/document-viewer";
import { ReviewPanel } from "@/components/review-panel";
import { PROCESSING, RISK_META, ReviewBadge, RiskBadge, StatusBadge } from "@/components/status";
import { RiskGauge } from "@/components/charts";
import { useToast } from "@/components/toaster";
import { api, download, fileUrl, type DocumentDetail, type RiskFinding, type WorkflowRun } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatBytes, formatDate, titleCase } from "@/lib/utils";

// ----------------------------------------------------------------------------- helpers
function Value({ value }: { value: unknown }) {
  if (value === null || value === undefined || value === "") return <span className="text-muted-foreground">—</span>;
  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="text-muted-foreground">—</span>;
    if (typeof value[0] === "object") {
      const cols = Array.from(new Set(value.flatMap((v) => Object.keys(v as object))));
      return (
        <Table className="rounded border text-xs">
          <TableHeader>
            <TableRow>
              {cols.map((c) => (
                <TableHead key={c}>{titleCase(c)}</TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {value.map((row, i) => (
              <TableRow key={i}>
                {cols.map((c) => (
                  <TableCell key={c}>{String((row as Record<string, unknown>)[c] ?? "—")}</TableCell>
                ))}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      );
    }
    return (
      <div className="flex flex-wrap gap-1">
        {value.map((v, i) => (
          <Badge key={i} variant="secondary">
            {String(v)}
          </Badge>
        ))}
      </div>
    );
  }
  if (typeof value === "object") return <KeyValues data={value as Record<string, unknown>} />;
  if (typeof value === "boolean") return <span>{value ? "Yes" : "No"}</span>;
  return <span className="break-words">{String(value)}</span>;
}

function KeyValues({ data }: { data: Record<string, unknown> }) {
  return (
    <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-[180px_1fr]">
      {Object.entries(data).map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-sm text-muted-foreground">{titleCase(k)}</dt>
          <dd className="min-w-0 text-sm">
            <Value value={v} />
          </dd>
        </div>
      ))}
    </dl>
  );
}

// ----------------------------------------------------------------------------- human-in-the-loop corrections
const isScalar = (v: unknown) => v === null || v === undefined || ["string", "number", "boolean"].includes(typeof v);

/** Parse an edited value back to the original field's type (numbers stay numbers, blanks become null). */
function coerce(input: string, original: unknown): unknown {
  const s = input.trim();
  if (s === "") return null;
  if (typeof original === "boolean") return s === "true";
  if (typeof original === "number" || original === null || original === undefined) {
    const n = Number(s.replace(/,/g, ""));
    if (/^-?[\d,]*\.?\d+$/.test(s) && Number.isFinite(n)) return n;
  }
  return s;
}

function EditableFields({ doc, onSaved }: { doc: DocumentDetail; onSaved: () => void }) {
  const toast = useToast();
  const data = doc.extracted?.data ?? {};
  const corrected = new Set(doc.extracted?.corrected_fields ?? []);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  function start() {
    setDraft(Object.fromEntries(Object.entries(data).filter(([, v]) => isScalar(v)).map(([k, v]) => [k, v === null || v === undefined ? "" : String(v)])));
    setEditing(true);
  }

  async function save() {
    const changes: Record<string, unknown> = {};
    for (const [k, raw] of Object.entries(draft)) {
      const next = coerce(raw, data[k]);
      if (next !== (data[k] ?? null)) changes[k] = next;
    }
    if (!Object.keys(changes).length) return setEditing(false);
    setBusy(true);
    try {
      await api(`/api/documents/${doc.id}/extracted`, { method: "PATCH", body: JSON.stringify({ changes }) });
      const n = Object.keys(changes).length;
      toast({ kind: "success", title: `${n} correction${n === 1 ? "" : "s"} saved`, description: `Future ${titleCase(doc.doc_type ?? "document")} extractions will learn from ${n === 1 ? "it" : "them"}.` });
      setEditing(false);
      onSaved();
    } catch (e) {
      toast({ kind: "error", title: "Couldn't save corrections", description: (e as Error).message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-start justify-between gap-2 space-y-0">
        <div className="space-y-1.5">
          <CardTitle className="text-base">Structured fields</CardTitle>
          <CardDescription>
            Schema: {doc.extracted?.schema ?? "—"} (selected from the detected document type)
            {corrected.size > 0 && <> · {corrected.size} field{corrected.size === 1 ? "" : "s"} corrected by {doc.extracted?.corrected_by}</>}
          </CardDescription>
        </div>
        {!editing && Object.keys(data).length > 0 && <Button size="sm" variant="outline" onClick={start}><Pencil /> Correct fields</Button>}
        {editing && (
          <div className="flex gap-2">
            <Button size="sm" onClick={save} disabled={busy}>{busy ? <Loader2 className="animate-spin" /> : <CheckCircle2 />} Save corrections</Button>
            <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>Cancel</Button>
          </div>
        )}
      </CardHeader>
      <CardContent>
        {Object.keys(data).length === 0 ? (
          <p className="text-sm text-muted-foreground">Nothing extracted yet.</p>
        ) : (
          <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-[180px_1fr]">
            {Object.entries(data).map(([k, v]) => (
              <div key={k} className="contents">
                <dt className="flex items-center gap-1.5 text-sm text-muted-foreground">
                  {titleCase(k)}
                  {corrected.has(k) && <Badge variant="info" className="px-1.5 py-0 text-[10px]" title={`Corrected by ${doc.extracted?.corrected_by}`}>corrected</Badge>}
                </dt>
                <dd className="min-w-0 text-sm">
                  {editing && k in draft ? (
                    typeof v === "boolean" ? (
                      <NativeSelect aria-label={titleCase(k)} value={draft[k]} onChange={(e) => setDraft({ ...draft, [k]: e.target.value })}>
                        <option value="true">Yes</option><option value="false">No</option>
                      </NativeSelect>
                    ) : (
                      <Input aria-label={titleCase(k)} value={draft[k]} onChange={(e) => setDraft({ ...draft, [k]: e.target.value })} className="h-8" />
                    )
                  ) : (
                    <Value value={v} />
                  )}
                </dd>
              </div>
            ))}
          </dl>
        )}
        {editing && <p className="mt-4 text-xs text-muted-foreground">Lists and tables aren&apos;t editable here. Each correction is stored and shown to the model as an example on future extractions of this document type.</p>}
      </CardContent>
    </Card>
  );
}

function RiskCard({ r, onShow }: { r: RiskFinding; onShow?: () => void }) {
  const meta = RISK_META[r.severity] ?? RISK_META.low;
  return (
    <div className="glass relative overflow-hidden rounded-xl p-4 pl-5">
      <span className="absolute inset-y-0 left-0 w-1" style={{ background: meta.color }} aria-hidden />
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{r.title}</span>
        <RiskBadge level={r.severity} />
        <Badge variant="outline">{titleCase(r.category)}</Badge>
        {r.regulation && <Badge variant="info">{r.regulation}</Badge>}
        <span className="ml-auto text-xs text-muted-foreground">
          {r.source === "llm" ? "AI review" : r.source === "presidio" ? "Presidio" : "Rule engine"}
        </span>
      </div>
      {r.description && r.description !== r.title && <p className="mt-2 text-sm">{r.description}</p>}
      {r.evidence && (
        <div className="mt-2 flex items-start gap-2">
          <blockquote className="flex-1 border-l-2 pl-3 text-sm italic text-muted-foreground">“{r.evidence}”</blockquote>
          {onShow && <Button size="sm" variant="ghost" onClick={onShow}><TextSearch /> Show in document</Button>}
        </div>
      )}
      {r.recommendation && (
        <p className="mt-2 text-sm">
          <span className="font-medium">Recommendation: </span>
          {r.recommendation}
        </p>
      )}
    </div>
  );
}

// ----------------------------------------------------------------------------- custom extraction
function CustomExtraction({ doc, onDone }: { doc: DocumentDetail; onDone: () => void }) {
  const [fields, setFields] = useState([{ name: "", description: "", type: "string" }]);
  const [instructions, setInstructions] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function run() {
    setBusy(true);
    setErr(null);
    try {
      await api(`/api/documents/${doc.id}/extract`, {
        method: "POST",
        body: JSON.stringify({ fields: fields.filter((f) => f.name.trim()), instructions }),
      });
      onDone();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Custom extraction</CardTitle>
        <CardDescription>Define your own fields — Claude fills them using schema-validated structured output.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-2">
        {fields.map((f, i) => (
          <div key={i} className="flex flex-wrap gap-2">
            <Input className="w-44" placeholder="field_name" value={f.name} onChange={(e) => setFields(fields.map((x, j) => (j === i ? { ...x, name: e.target.value.replace(/\s+/g, "_") } : x)))} />
            <Input className="min-w-40 flex-1" placeholder="What to extract" value={f.description} onChange={(e) => setFields(fields.map((x, j) => (j === i ? { ...x, description: e.target.value } : x)))} />
            <NativeSelect value={f.type} onChange={(e) => setFields(fields.map((x, j) => (j === i ? { ...x, type: e.target.value } : x)))}>
              {["string", "number", "date", "boolean", "list"].map((t) => (
                <option key={t}>{t}</option>
              ))}
            </NativeSelect>
            <Button variant="ghost" size="icon" onClick={() => setFields(fields.filter((_, j) => j !== i))} disabled={fields.length === 1} aria-label="Remove field">
              <X />
            </Button>
          </div>
        ))}
        <Input placeholder="Optional instructions (e.g. amounts in USD)" value={instructions} onChange={(e) => setInstructions(e.target.value)} />
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={() => setFields([...fields, { name: "", description: "", type: "string" }])}>
            <Plus /> Field
          </Button>
          <Button size="sm" onClick={run} disabled={busy || !fields.some((f) => f.name.trim())}>
            {busy ? <Loader2 className="animate-spin" /> : <Sparkles />} Extract
          </Button>
        </div>
        {err && <p className="text-sm text-destructive">{err}</p>}
      </CardContent>
    </Card>
  );
}

// ----------------------------------------------------------------------------- preview
function FilePreview({ doc }: { doc: DocumentDetail }) {
  const [url, setUrl] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const isPdf = doc.content_type === "application/pdf" || doc.filename.toLowerCase().endsWith(".pdf");
  const isImage = doc.content_type.startsWith("image/");

  useEffect(() => {
    if (!isPdf && !isImage) return;
    let objectUrl: string | null = null;
    fileUrl(doc.id)
      .then((u) => {
        objectUrl = u;
        setUrl(u);
      })
      .catch((e) => setErr(e.message));
    return () => {
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [doc.id, isPdf, isImage]);

  if (doc.status === "quarantined") return <Card><CardContent className="p-6 text-sm text-muted-foreground">Preview disabled: this file is quarantined.</CardContent></Card>;
  if (!isPdf && !isImage)
    return <Card><CardContent className="p-6 text-sm text-muted-foreground">Inline preview is available for PDFs and images. Use the Content tab to read the extracted text, or download the original.</CardContent></Card>;
  if (err) return <p className="text-sm text-destructive">{err}</p>;
  if (!url) return <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />;
  return (
    <Card className="overflow-hidden p-2">
      {isPdf ? (
        <iframe src={url} title={doc.filename} className="h-[78vh] w-full rounded-lg bg-white" />
      ) : (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={url} alt={doc.filename} className="mx-auto max-h-[78vh] rounded-lg object-contain" />
      )}
    </Card>
  );
}

// ----------------------------------------------------------------------------- page
export default function DocumentPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { can } = useAuth();
  const [doc, setDoc] = useState<DocumentDetail | null>(null);
  const [runs, setRuns] = useState<WorkflowRun[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [redactedText, setRedactedText] = useState<string | null>(null);
  const [showRedacted, setShowRedacted] = useState(false);
  const [viewer, setViewer] = useState<ViewerTarget | null>(null);
  const closeViewer = useCallback(() => setViewer(null), []);
  const toast = useToast();

  const load = useCallback(async () => {
    try {
      setDoc(await api<DocumentDetail>(`/api/documents/${id}`));
      if (can("workflows:read")) setRuns(await api<WorkflowRun[]>(`/api/workflows/runs?document_id=${id}`));
    } catch (e) {
      setError((e as Error).message);
    }
  }, [id, can]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    if (!doc || !PROCESSING.has(doc.status)) return;
    const t = setInterval(load, 2500);
    return () => clearInterval(t);
  }, [doc, load]);

  async function act(fn: () => Promise<unknown>, success: string) {
    try {
      await fn();
      toast({ kind: "success", title: success });
      load();
    } catch (e) {
      toast({ kind: "error", title: "Action failed", description: (e as Error).message });
    }
  }

  const setReview = (review_status: string) =>
    act(() => api(`/api/documents/${id}`, { method: "PATCH", body: JSON.stringify({ review_status }) }), `Marked as ${titleCase(review_status)}`);

  const setVisibility = (visibility: "org" | "private") =>
    act(() => api(`/api/documents/${id}/visibility`, { method: "PUT", body: JSON.stringify({ visibility }) }),
      visibility === "private" ? "Now private to the uploader and admins" : "Shared with your organisation");

  const reprocess = (analysisOnly: boolean) =>
    act(() => api(`/api/documents/${id}/reprocess?analysis_only=${analysisOnly}`, { method: "POST" }), analysisOnly ? "Re-analysis queued" : "Reprocessing queued");

  async function remove() {
    if (!confirm("Delete this document permanently? This removes the file, its index entries and analysis. It cannot be undone.")) return;
    try {
      await api(`/api/documents/${id}`, { method: "DELETE" });
      toast({ kind: "success", title: "Document deleted" });
      router.push("/documents");
    } catch (e) {
      toast({ kind: "error", title: "Delete failed", description: (e as Error).message });
    }
  }

  async function runWorkflows() {
    await act(() => api("/api/workflows/run", { method: "POST", body: JSON.stringify({ document_id: id }) }), "Workflows queued");
    setTimeout(load, 2000);
  }

  async function toggleRedacted() {
    if (!showRedacted && redactedText === null) {
      const r = await api<{ text: string }>(`/api/documents/${id}/text?redacted=true`);
      setRedactedText(r.text);
    }
    setShowRedacted(!showRedacted);
  }

  if (error) return <p className="text-destructive">{error}</p>;
  if (!doc) return <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />;

  const processing = PROCESSING.has(doc.status);
  const risks = doc.risks ?? [];
  const viewable = doc.status !== "quarantined" && doc.page_count > 0;

  return (
    <div className="mx-auto max-w-6xl">
      {viewer && <DocumentViewer target={viewer} onClose={closeViewer} />}
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="truncate text-2xl font-semibold tracking-tight">{doc.classification?.title || doc.filename}</h1>
            <StatusBadge status={doc.status} />
            <ReviewBadge status={doc.review_status} />
          </div>
          <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted-foreground">
            <span className="inline-flex items-center gap-1">
              <FileText className="h-3.5 w-3.5" /> {doc.filename}
            </span>
            <span>{formatBytes(doc.size_bytes)}</span>
            {doc.page_count > 0 && <span>{doc.page_count} pages</span>}
            {doc.doc_type && <Badge variant="secondary">{titleCase(doc.doc_type)}</Badge>}
            {doc.classification?.confidence != null && <span>{Math.round(doc.classification.confidence * 100)}% confidence</span>}
            {doc.ocr_used && (
              <span className="inline-flex items-center gap-1">
                <ScanText className="h-3.5 w-3.5" /> OCR {doc.ocr_confidence != null && `${Math.round(doc.ocr_confidence * 100)}%`}
              </span>
            )}
            <span>{formatDate(doc.created_at)}</span>
            <span>by {doc.uploaded_by}</span>
            <button
              type="button"
              className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 hover:bg-muted"
              title={doc.visibility === "private" ? "Only the uploader and admins can see this document. Click to share it with your organisation." : "Everyone with document access can see this. Click to make it private to the uploader and admins."}
              onClick={() => setVisibility(doc.visibility === "private" ? "org" : "private")}
            >
              {doc.visibility === "private" ? <Lock className="h-3.5 w-3.5" /> : <Users className="h-3.5 w-3.5" />}
              {doc.visibility === "private" ? "Private" : "Shared with organisation"}
            </button>
          </div>
          {doc.tags.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-1">
              {doc.tags.map((t) => (
                <Badge key={t} variant="outline">
                  {t}
                </Badge>
              ))}
            </div>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          {doc.status !== "quarantined" && (
            <Button variant="outline" size="sm" onClick={async () => window.open(await fileUrl(doc.id), "_blank")}>
              <Download /> Original
            </Button>
          )}
          {can("exports:read") && doc.status === "completed" && (
            <Button variant="outline" size="sm" onClick={() => download(`/api/documents/${doc.id}/export.json`, `${doc.filename.replace(/\.[^.]+$/, "")}.json`).catch((e) => toast({ kind: "error", title: "Export failed", description: e.message }))}>
              <FileJson /> Export JSON
            </Button>
          )}
          {can("documents:write") && (
            <>
              <Button variant="outline" size="sm" onClick={() => setReview("approved")}>
                <CheckCircle2 /> Approve
              </Button>
              <Button variant="outline" size="sm" onClick={() => setReview("escalated")}>
                <AlertTriangle /> Escalate
              </Button>
              <Button variant="outline" size="sm" onClick={() => reprocess(true)} disabled={processing || !doc.page_count}>
                <RefreshCw /> Re-analyze
              </Button>
            </>
          )}
          {can("documents:delete") && (
            <Button variant="ghost" size="sm" onClick={remove} aria-label="Delete document">
              <Trash2 />
            </Button>
          )}
        </div>
      </div>

      {processing && (
        <Card className="mt-4">
          <CardContent className="flex items-center gap-4 p-4">
            <Loader2 className="h-5 w-5 animate-spin text-primary" />
            <div className="flex-1">
              <div className="text-sm font-medium">{titleCase(doc.status)}…</div>
              <Progress value={doc.progress} className="mt-2" />
            </div>
            <span className="text-sm tabular-nums text-muted-foreground">{doc.progress}%</span>
          </CardContent>
        </Card>
      )}
      {doc.error && (
        <Card className="mt-4 border-destructive/40">
          <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4 text-sm">
            <span className="text-destructive">{doc.error}</span>
            {doc.status === "failed" && can("documents:write") && (
              <Button size="sm" variant="outline" onClick={() => reprocess(false)}>
                Retry
              </Button>
            )}
          </CardContent>
        </Card>
      )}

      <Tabs defaultValue="summary" className="mt-6">
        <TabsList>
          <TabsTrigger value="summary"><Sparkles /> Summary</TabsTrigger>
          <TabsTrigger value="data"><Database /> Extracted data</TabsTrigger>
          <TabsTrigger value="risk"><ShieldAlert /> Risk & compliance {risks.length > 0 && <Badge variant="secondary" className="ml-1 px-1.5">{risks.length}</Badge>}</TabsTrigger>
          <TabsTrigger value="content"><ScanText /> Content</TabsTrigger>
          <TabsTrigger value="preview"><Eye /> Preview</TabsTrigger>
          <TabsTrigger value="chat"><Bot /> Chat</TabsTrigger>
          <TabsTrigger value="review"><ClipboardCheck /> Review</TabsTrigger>
          <TabsTrigger value="workflows"><Workflow /> Workflows</TabsTrigger>
        </TabsList>

        {/* Summary */}
        <TabsContent value="summary" className="grid gap-4 lg:grid-cols-3">
          <Card className="lg:col-span-2">
            <CardHeader>
              <CardTitle className="text-base">Executive summary</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4 text-sm leading-relaxed">
              {doc.summary?.executive_summary ? <p>{doc.summary.executive_summary}</p> : <p className="text-muted-foreground">{processing ? "Generating…" : "No summary available."}</p>}
              {!!doc.summary?.key_points?.length && (
                <div>
                  <h4 className="mb-2 font-medium">Key points</h4>
                  <ul className="list-disc space-y-1 pl-5">
                    {doc.summary.key_points.map((k, i) => <li key={i}>{k}</li>)}
                  </ul>
                </div>
              )}
              {!!doc.summary?.action_items?.length && (
                <div>
                  <h4 className="mb-2 flex items-center gap-1.5 font-medium"><ListChecks className="h-4 w-4" /> Action items</h4>
                  <ul className="list-disc space-y-1 pl-5">
                    {doc.summary.action_items.map((k, i) => <li key={i}>{k}</li>)}
                  </ul>
                </div>
              )}
            </CardContent>
          </Card>
          <div className="space-y-4">
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-base">Risk score</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3 text-sm">
                <RiskGauge score={doc.risk_score} level={doc.risk_level} />
                <p className="text-center text-muted-foreground">{risks.length} finding(s) · {doc.pii?.reduce((n, p) => n + p.count, 0) ?? 0} PII entities</p>
              </CardContent>
            </Card>
            {doc.summary?.entities && Object.keys(doc.summary.entities).length > 0 && (
              <Card>
                <CardHeader className="pb-3">
                  <CardTitle className="text-base">Entities</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  {Object.entries(doc.summary.entities).filter(([, v]) => v?.length).map(([k, v]) => (
                    <div key={k}>
                      <div className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">{titleCase(k)}</div>
                      <div className="flex flex-wrap gap-1">{v.slice(0, 12).map((e, i) => <Badge key={i} variant="secondary">{e}</Badge>)}</div>
                    </div>
                  ))}
                </CardContent>
              </Card>
            )}
          </div>
        </TabsContent>

        {/* Extracted data */}
        <TabsContent value="data" className="space-y-4">
          {can("extract:run") ? (
            <EditableFields doc={doc} onSaved={load} />
          ) : (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Structured fields</CardTitle>
                <CardDescription>Schema: {doc.extracted?.schema ?? "—"} (selected from the detected document type)</CardDescription>
              </CardHeader>
              <CardContent>{doc.extracted?.data ? <KeyValues data={doc.extracted.data} /> : <p className="text-sm text-muted-foreground">Nothing extracted yet.</p>}</CardContent>
            </Card>
          )}
          {doc.extracted?.custom && (
            <Card>
              <CardHeader><CardTitle className="text-base">Custom fields</CardTitle></CardHeader>
              <CardContent><KeyValues data={doc.extracted.custom} /></CardContent>
            </Card>
          )}
          {can("extract:run") && doc.status === "completed" && <CustomExtraction doc={doc} onDone={load} />}
          {!!doc.tables?.length && (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Tables ({doc.tables.length})</CardTitle>
                <CardDescription>Detected by Docling table-structure analysis</CardDescription>
              </CardHeader>
              <CardContent className="space-y-6">
                {doc.tables.map((t, i) => (
                  <div key={i}>
                    <div className="mb-1 text-xs text-muted-foreground">Table {i + 1}{t.page ? ` · page ${t.page}` : ""}</div>
                    <Value value={t.rows} />
                  </div>
                ))}
              </CardContent>
            </Card>
          )}
        </TabsContent>

        {/* Risk */}
        <TabsContent value="risk" className="space-y-4">
          {risks.length === 0 ? (
            <Card><CardContent className="p-6 text-sm text-muted-foreground">No risks detected.</CardContent></Card>
          ) : (
            risks.map((r, i) => (
              <RiskCard key={i} r={r} onShow={viewable && r.evidence && !/\*{3,}/.test(r.evidence) /* masked PII samples can't be located */ ? () => setViewer({ documentId: doc.id, highlight: r.evidence, label: r.title }) : undefined} />
            ))
          )}
          {!!doc.pii?.length && (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Personal data (Presidio)</CardTitle>
                <CardDescription>Samples are masked; raw values are never stored in findings.</CardDescription>
              </CardHeader>
              <CardContent>
                <Table>
                  <TableHeader>
                    <TableRow><TableHead>Entity</TableHead><TableHead>Count</TableHead><TableHead>Confidence</TableHead><TableHead>Samples</TableHead></TableRow>
                  </TableHeader>
                  <TableBody>
                    {doc.pii.map((p) => (
                      <TableRow key={p.entity_type}>
                        <TableCell className="font-medium">{p.entity_type}</TableCell>
                        <TableCell>{p.count}</TableCell>
                        <TableCell>{Math.round(p.max_score * 100)}%</TableCell>
                        <TableCell className="font-mono text-xs">{p.samples.join(", ")}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
          )}
        </TabsContent>

        {/* Content */}
        <TabsContent value="content" className="space-y-3">
          <div className="flex justify-end">
            <Button variant="outline" size="sm" onClick={toggleRedacted} disabled={!doc.page_count}>
              <ShieldAlert /> {showRedacted ? "Show original" : "Show PII-redacted"}
            </Button>
          </div>
          {showRedacted ? (
            <Card><CardContent className="p-5"><pre className="whitespace-pre-wrap font-sans text-sm">{redactedText}</pre></CardContent></Card>
          ) : (
            (doc.pages ?? []).map((p) => (
              <Card key={p.page}>
                <CardHeader className="flex-row items-center justify-between space-y-0 pb-2">
                  <CardTitle className="text-sm">Page {p.page}</CardTitle>
                  <div className="flex items-center gap-2">
                    {p.ocr && <Badge variant="info">OCR {p.confidence != null && `${Math.round(p.confidence * 100)}%`}</Badge>}
                    {viewable && <Button size="sm" variant="ghost" onClick={() => setViewer({ documentId: doc.id, page: p.page })}><Eye /> View original</Button>}
                  </div>
                </CardHeader>
                <CardContent>
                  <pre className="max-h-96 overflow-auto whitespace-pre-wrap font-sans text-sm text-muted-foreground">{p.text || "(empty page)"}</pre>
                </CardContent>
              </Card>
            ))
          )}
        </TabsContent>

        {/* Preview */}
        <TabsContent value="preview">
          <FilePreview doc={doc} />
        </TabsContent>

        {/* Chat */}
        <TabsContent value="chat">
          {doc.status === "completed" ? <ChatPanel documentIds={[doc.id]} className="h-[640px]" /> : <p className="text-sm text-muted-foreground">Chat is available once processing completes.</p>}
        </TabsContent>

        {/* Review: approvals + discussion */}
        <TabsContent value="review">
          <ReviewPanel documentId={doc.id} onChanged={load} />
        </TabsContent>

        {/* Workflows */}
        <TabsContent value="workflows" className="space-y-3">
          {can("workflows:run") && (
            <Button size="sm" onClick={runWorkflows} disabled={doc.status !== "completed"}>
              <Workflow /> Run matching workflows
            </Button>
          )}
          {runs.length === 0 && <p className="text-sm text-muted-foreground">No workflow runs yet.</p>}
          {runs.map((r) => (
            <Card key={r.id}>
              <CardContent className="p-4">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium">{r.rule_name}</span>
                  <div className="flex items-center gap-2">
                    <Badge variant={r.status === "success" ? "success" : "danger"}>{r.status}</Badge>
                    <span className="text-xs text-muted-foreground">{formatDate(r.created_at)}</span>
                  </div>
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {r.results.map((res, i) => (
                    <Badge key={i} variant={res.ok === false ? "danger" : "outline"}>
                      {String(res.action)}
                    </Badge>
                  ))}
                </div>
              </CardContent>
            </Card>
          ))}
        </TabsContent>
      </Tabs>
    </div>
  );
}
