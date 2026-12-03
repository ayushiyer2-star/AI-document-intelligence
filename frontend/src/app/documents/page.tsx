"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Link2, Loader2, RefreshCw, ScanText, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input, NativeSelect } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { PageHeader } from "@/components/page-header";
import { PROCESSING, ReviewBadge, RiskBadge, StatusBadge } from "@/components/status";
import { api, type DocumentSummary } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useToast } from "@/components/toaster";
import { cn, formatBytes, formatDate, titleCase } from "@/lib/utils";

const ACCEPT = ".pdf,.png,.jpg,.jpeg,.tif,.tiff,.bmp,.webp,.docx,.pptx,.xlsx,.html,.htm,.md,.txt,.csv,.json";
const DOC_TYPES = ["invoice", "contract", "resume", "financial_statement", "purchase_order", "receipt", "legal_notice", "policy", "report", "letter", "form", "other"];

interface UploadResult {
  document: DocumentSummary;
  duplicate: boolean;
}

export default function DocumentsPage() {
  const { can } = useAuth();
  const [docs, setDocs] = useState<DocumentSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [filters, setFilters] = useState({ q: "", doc_type: "", risk_level: "", status: "" });
  const [uploading, setUploading] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [url, setUrl] = useState("");
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const toast = useToast();

  // Deep link from the top bar / command palette: /documents?upload=1 opens the file picker
  useEffect(() => {
    if (new URLSearchParams(window.location.search).get("upload") === "1") {
      window.history.replaceState(null, "", "/documents");
      setTimeout(() => fileInput.current?.click(), 150);
    }
  }, []);

  const load = useCallback(async () => {
    const params = new URLSearchParams({ limit: "100" });
    Object.entries(filters).forEach(([k, v]) => v && params.set(k, v));
    try {
      const res = await api<{ items: DocumentSummary[]; total: number }>(`/api/documents?${params}`);
      setDocs(res.items);
      setTotal(res.total);
    } catch (e) {
      setNotice({ kind: "err", text: (e as Error).message });
    }
  }, [filters]);

  useEffect(() => {
    load();
  }, [load]);

  // Poll while anything is still processing
  useEffect(() => {
    if (!docs.some((d) => PROCESSING.has(d.status))) return;
    const t = setInterval(load, 2500);
    return () => clearInterval(t);
  }, [docs, load]);

  async function upload(files: FileList | File[]) {
    const list = Array.from(files);
    if (!list.length) return;
    setUploading(true);
    setNotice(null);
    const form = new FormData();
    list.forEach((f) => form.append("files", f));
    try {
      const res = await api<UploadResult[]>("/api/documents/upload", { method: "POST", body: form });
      const dupes = res.filter((r) => r.duplicate).length;
      toast({
        kind: "success",
        title: `${res.length - dupes} document(s) uploaded`,
        description: `${dupes ? `${dupes} duplicate(s) skipped · ` : ""}Scanning, OCR and analysis started.`,
      });
      setNotice(null);
      load();
    } catch (e) {
      toast({ kind: "error", title: "Upload failed", description: (e as Error).message });
    } finally {
      setUploading(false);
      if (fileInput.current) fileInput.current.value = "";
    }
  }

  async function ingestUrl() {
    if (!url) return;
    setUploading(true);
    try {
      const r = await api<UploadResult>("/api/documents/ingest-url", { method: "POST", body: JSON.stringify({ url }) });
      toast(r.duplicate ? { kind: "info", title: "Already ingested", description: "This file is a duplicate." } : { kind: "success", title: `Ingesting ${r.document.filename}` });
      setUrl("");
      load();
    } catch (e) {
      toast({ kind: "error", title: "URL ingestion failed", description: (e as Error).message });
    } finally {
      setUploading(false);
    }
  }

  const canWrite = can("documents:write");

  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader eyebrow="Workspace" title="Documents" description="Ingest, track and review every document. Processing runs in the background and updates live.">
        <Button variant="secondary" onClick={load}>
          <RefreshCw /> Refresh
        </Button>
      </PageHeader>

      {canWrite && (
        <div className="grid gap-4 lg:grid-cols-[2fr_1fr]">
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragOver(true);
            }}
            onDragLeave={() => setDragOver(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragOver(false);
              upload(e.dataTransfer.files);
            }}
            onClick={() => fileInput.current?.click()}
            className={cn(
              "glass group relative flex cursor-pointer flex-col items-center justify-center overflow-hidden rounded-xl border-2 border-dashed !border-primary/30 px-6 py-12 text-center transition-all hover:!border-primary/60",
              dragOver && "scale-[1.01] !border-primary bg-primary/10",
            )}
          >
            <div className="pointer-events-none absolute inset-x-0 -top-24 mx-auto h-48 w-2/3 rounded-full bg-gradient-to-r from-indigo-400/30 via-violet-400/30 to-sky-300/30 blur-3xl transition-opacity group-hover:opacity-100 opacity-60" />
            <span className="relative grid h-14 w-14 place-items-center rounded-2xl bg-gradient-to-br from-indigo-500 to-violet-600 text-white shadow-[0_10px_30px_-8px_rgb(99_102_241/0.7)]">
              {uploading ? <Loader2 className="h-6 w-6 animate-spin" /> : <Upload className="h-6 w-6" />}
            </span>
            <p className="relative mt-4 font-medium">{uploading ? "Uploading…" : "Drop files here or click to browse"}</p>
            <p className="relative mt-1 text-xs text-muted-foreground">
              PDF (digital or scanned), images, Word, PowerPoint, Excel, HTML, Markdown, text, CSV · virus-scanned, de-duplicated
            </p>
            <input ref={fileInput} type="file" multiple accept={ACCEPT} className="hidden" onChange={(e) => e.target.files && upload(e.target.files)} />
          </div>
          <Card>
            <CardContent className="space-y-3 p-5">
              <div className="flex items-center gap-2 font-medium">
                <Link2 className="h-4 w-4" /> Ingest from URL
              </div>
              <Input placeholder="https://example.com/report.pdf" value={url} onChange={(e) => setUrl(e.target.value)} />
              <Button className="w-full" variant="secondary" disabled={!url || uploading} onClick={ingestUrl}>
                Fetch & ingest
              </Button>
              <p className="text-xs text-muted-foreground">
                Automated sources (email, drives, scanners) can post to <code className="rounded bg-muted px-1">/api/ingest/webhook</code> via n8n.
              </p>
            </CardContent>
          </Card>
        </div>
      )}

      {notice && (
        <p className={cn("mt-3 text-sm", notice.kind === "err" ? "text-destructive" : "text-emerald-600 dark:text-emerald-400")}>{notice.text}</p>
      )}

      <div className="mt-6 flex flex-wrap gap-2">
        <Input className="w-64" placeholder="Search filename or type…" value={filters.q} onChange={(e) => setFilters({ ...filters, q: e.target.value })} />
        <NativeSelect value={filters.doc_type} onChange={(e) => setFilters({ ...filters, doc_type: e.target.value })}>
          <option value="">All types</option>
          {DOC_TYPES.map((t) => (
            <option key={t} value={t}>
              {titleCase(t)}
            </option>
          ))}
        </NativeSelect>
        <NativeSelect value={filters.risk_level} onChange={(e) => setFilters({ ...filters, risk_level: e.target.value })}>
          <option value="">All risk levels</option>
          {["low", "medium", "high", "critical"].map((t) => (
            <option key={t} value={t}>
              {titleCase(t)}
            </option>
          ))}
        </NativeSelect>
        <NativeSelect value={filters.status} onChange={(e) => setFilters({ ...filters, status: e.target.value })}>
          <option value="">All statuses</option>
          {["completed", "analyzing", "failed", "quarantined"].map((t) => (
            <option key={t} value={t}>
              {titleCase(t)}
            </option>
          ))}
        </NativeSelect>
        <span className="ml-auto self-center text-sm text-muted-foreground">{total} documents</span>
      </div>

      <Card className="mt-3">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Document</TableHead>
              <TableHead>Type</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>Risk</TableHead>
              <TableHead className="hidden md:table-cell">Pages</TableHead>
              <TableHead className="hidden lg:table-cell">Uploaded</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {docs.length === 0 && (
              <TableRow>
                <TableCell colSpan={6} className="py-10 text-center text-muted-foreground">
                  No documents found
                </TableCell>
              </TableRow>
            )}
            {docs.map((d) => (
              <TableRow key={d.id}>
                <TableCell className="max-w-xs">
                  <Link href={`/documents/${d.id}`} className="flex items-center gap-2.5 font-medium hover:text-primary">
                    <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-primary/10 text-[10px] font-bold uppercase text-primary">
                      {d.filename.split(".").pop()?.slice(0, 4)}
                    </span>
                    <span className="truncate">{d.filename}</span>
                  </Link>
                  <div className="mt-1 flex items-center gap-1.5 pl-[42px] text-xs text-muted-foreground">
                    {formatBytes(d.size_bytes)}
                    {d.ocr_used && (
                      <span className="inline-flex items-center gap-0.5">
                        · <ScanText className="h-3 w-3" /> OCR
                      </span>
                    )}
                    <ReviewBadge status={d.review_status} />
                  </div>
                </TableCell>
                <TableCell>{titleCase(d.doc_type)}</TableCell>
                <TableCell className="min-w-36">
                  <StatusBadge status={d.status} />
                  {PROCESSING.has(d.status) && <Progress value={d.progress} className="mt-1.5 w-28" />}
                </TableCell>
                <TableCell>
                  <RiskBadge level={d.risk_level} score={d.risk_score} />
                </TableCell>
                <TableCell className="hidden md:table-cell tabular-nums">{d.page_count || "—"}</TableCell>
                <TableCell className="hidden text-xs text-muted-foreground lg:table-cell">
                  {formatDate(d.created_at)}
                  <div>{d.uploaded_by}</div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>
    </div>
  );
}
