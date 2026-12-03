"use client";

import { useCallback, useEffect, useState } from "react";
import { ClipboardCheck, FileUp, FlaskConical, Loader2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/page-header";
import { api, type DocumentSummary, type EvalRun } from "@/lib/api";
import { formatDate, titleCase } from "@/lib/utils";

type Golden = { question: string; reference?: string };
type Accuracy = {
  documents: number;
  fields: number;
  errors: number;
  accuracy: number | null;
  by_type: { doc_type: string; documents: number; fields: number; errors: number; accuracy: number }[];
};

/** Parse a golden set: CSV with a header row (question,reference) or JSON ([{question, reference}] or JSON lines). */
function parseGolden(text: string): Golden[] {
  const t = text.trim();
  if (!t) return [];
  const clean = (rows: unknown[]): Golden[] =>
    rows
      .filter((r): r is Record<string, unknown> => !!r && typeof r === "object")
      .map((r) => ({ question: String(r.question ?? "").trim(), reference: String(r.reference ?? r.answer ?? "").trim() }))
      .filter((r) => r.question);
  if (t.startsWith("[")) return clean(JSON.parse(t));
  if (t.startsWith("{")) return clean(t.split(/\r?\n/).filter(Boolean).map((l) => JSON.parse(l)));
  const rows = csvRows(t);
  const head = rows[0].map((h) => h.trim().toLowerCase());
  const qi = head.indexOf("question");
  const ri = Math.max(head.indexOf("reference"), head.indexOf("answer"));
  if (qi < 0) throw new Error('The CSV needs a header row with a "question" column (and optionally "reference").');
  return rows.slice(1).map((r) => ({ question: (r[qi] || "").trim(), reference: ri >= 0 ? (r[ri] || "").trim() : "" })).filter((r) => r.question);
}

function csvRows(text: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [], cell = "", quoted = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (quoted) {
      if (ch === '"' && text[i + 1] === '"') { cell += '"'; i++; }
      else if (ch === '"') quoted = false;
      else cell += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === ",") { row.push(cell); cell = ""; }
    else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && text[i + 1] === "\n") i++;
      row.push(cell); rows.push(row); row = []; cell = "";
    } else cell += ch;
  }
  if (cell || row.length) { row.push(cell); rows.push(row); }
  return rows.filter((r) => r.some((c) => c.trim()));
}

export default function EvaluationPage() {
  const [docs, setDocs] = useState<DocumentSummary[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [num, setNum] = useState(5);
  const [golden, setGolden] = useState<Golden[]>([]);
  const [goldenName, setGoldenName] = useState("");
  const [runs, setRuns] = useState<EvalRun[]>([]);
  const [accuracy, setAccuracy] = useState<Accuracy | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api<EvalRun[]>("/api/eval").then(setRuns).catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    api<{ items: DocumentSummary[] }>("/api/documents?status=completed&limit=200").then((r) => setDocs(r.items)).catch(() => {});
    api<Accuracy>("/api/eval/extraction-accuracy").then(setAccuracy).catch(() => {});
    load();
  }, [load]);

  useEffect(() => {
    if (!runs.some((r) => r.status === "pending" || r.status === "running")) return;
    const t = setInterval(load, 4000);
    return () => clearInterval(t);
  }, [runs, load]);

  async function readGolden(file: File | undefined) {
    if (!file) return;
    setError(null);
    try {
      const rows = parseGolden(await file.text());
      if (!rows.length) throw new Error("No questions found in that file.");
      if (rows.length > 200) throw new Error(`That file has ${rows.length} questions; the limit per run is 200.`);
      setGolden(rows);
      setGoldenName(file.name);
    } catch (e) {
      setGolden([]);
      setGoldenName("");
      setError(`Couldn't read the golden set: ${(e as Error).message}`);
    }
  }

  async function start() {
    setError(null);
    try {
      await api("/api/eval", {
        method: "POST",
        body: JSON.stringify({ document_ids: selected, num_questions: num, questions: golden }),
      });
      load();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const pct = (v: number | null) => (v == null ? "—" : `${(v * 100).toFixed(1)}%`);

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader title="Evaluation" description="Measure answer quality and extraction accuracy on your own documents. Ragas + DeepEval metrics are judged by Claude; scores are also sent to Langfuse.">
        <Button variant="outline" asChild><a href="http://localhost:3001" target="_blank" rel="noreferrer">Open Langfuse</a></Button>
      </PageHeader>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base"><ClipboardCheck className="h-4 w-4" /> Extraction accuracy (from human review)</CardTitle>
          <CardDescription>
            Field-level accuracy of the AI extraction, measured on documents your reviewers approved, rejected or corrected. Every corrected field counts as an error;
            every other filled field on a reviewed document counts as accepted. It grows more reliable as your team reviews more real documents.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {!accuracy || accuracy.documents === 0 ? (
            <p className="text-sm text-muted-foreground">No reviewed documents yet. Review or correct extracted fields on a few real documents to get a baseline.</p>
          ) : (
            <div className="space-y-3">
              <div className="grid gap-3 sm:grid-cols-4">
                {[["Accuracy", pct(accuracy.accuracy)], ["Reviewed documents", accuracy.documents], ["Fields checked", accuracy.fields], ["Fields corrected", accuracy.errors]].map(([k, v]) => (
                  <div key={k as string} className="rounded-lg border p-3">
                    <div className="text-xl font-semibold tabular-nums">{v}</div>
                    <div className="text-xs text-muted-foreground">{k}</div>
                  </div>
                ))}
              </div>
              <table className="w-full text-sm">
                <thead className="text-left text-xs text-muted-foreground">
                  <tr><th className="py-1.5 font-medium">Document type</th><th className="font-medium">Documents</th><th className="font-medium">Fields</th><th className="font-medium">Corrected</th><th className="font-medium">Accuracy</th></tr>
                </thead>
                <tbody>
                  {accuracy.by_type.map((r) => (
                    <tr key={r.doc_type} className="border-t">
                      <td className="py-1.5">{titleCase(r.doc_type)}</td>
                      <td className="tabular-nums">{r.documents}</td>
                      <td className="tabular-nums">{r.fields}</td>
                      <td className="tabular-nums">{r.errors}</td>
                      <td className="tabular-nums">{pct(r.accuracy)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      <Card className="mt-6">
        <CardHeader>
          <CardTitle className="text-base">New RAG evaluation</CardTitle>
          <CardDescription>
            Pick documents, then either upload a golden set of real questions with reference answers (most reliable), or let Claude generate a synthetic test set from the documents.
            The chat pipeline answers each question and Ragas/DeepEval score the answers.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex max-h-48 flex-wrap gap-2 overflow-y-auto">
            {docs.map((d) => (
              <button
                key={d.id}
                onClick={() => setSelected(selected.includes(d.id) ? selected.filter((x) => x !== d.id) : [...selected, d.id])}
                className={`rounded-md border px-2.5 py-1 text-sm ${selected.includes(d.id) ? "border-primary bg-accent text-accent-foreground" : "hover:bg-muted"}`}
              >
                {d.filename}
              </button>
            ))}
            {docs.length === 0 && <p className="text-sm text-muted-foreground">No processed documents yet.</p>}
          </div>
          <div className="flex flex-wrap items-center gap-3 rounded-lg border border-dashed p-3">
            <label className="inline-flex cursor-pointer items-center gap-2 text-sm font-medium">
              <FileUp className="h-4 w-4" /> Golden set (CSV or JSON)
              <input type="file" accept=".csv,.json,.jsonl,text/csv,application/json" className="sr-only" onChange={(e) => readGolden(e.target.files?.[0])} />
            </label>
            {golden.length ? (
              <>
                <Badge variant="success">{golden.length} question{golden.length === 1 ? "" : "s"} from {goldenName}</Badge>
                <Button variant="ghost" size="sm" onClick={() => { setGolden([]); setGoldenName(""); }}>Clear</Button>
              </>
            ) : (
              <span className="text-xs text-muted-foreground">Columns: <code>question</code>, <code>reference</code>. Without a file, a synthetic set is generated.</span>
            )}
          </div>
          <div className="flex items-center gap-2">
            {!golden.length && (
              <>
                <Input type="number" min={1} max={30} value={num} onChange={(e) => setNum(Number(e.target.value))} className="w-24" />
                <span className="text-sm text-muted-foreground">synthetic questions</span>
              </>
            )}
            <Button onClick={start} disabled={!selected.length}><FlaskConical /> Run evaluation</Button>
          </div>
          {error && <p className="text-sm text-destructive">{error}</p>}
        </CardContent>
      </Card>

      <div className="mt-6 space-y-4">
        {runs.map((r) => (
          <Card key={r.id}>
            <CardHeader className="pb-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <CardTitle className="flex items-center gap-2 text-sm">
                  {(r.status === "running" || r.status === "pending") && <Loader2 className="h-4 w-4 animate-spin" />}
                  Run {r.id.slice(0, 8)} · {r.document_ids.length} document(s)
                  {r.metrics && typeof r.metrics.golden_set === "number" && r.metrics.golden_set > 0 ? <Badge variant="outline">golden set</Badge> : null}
                </CardTitle>
                <div className="flex items-center gap-2">
                  <Badge variant={r.status === "completed" ? "success" : r.status === "failed" ? "danger" : "info"}>{r.status}</Badge>
                  <span className="text-xs text-muted-foreground">{formatDate(r.created_at)}</span>
                </div>
              </div>
            </CardHeader>
            <CardContent>
              {r.error && <p className="text-sm text-destructive">{r.error}</p>}
              {r.metrics && r.status === "completed" && (
                <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-4">
                  {Object.entries(r.metrics)
                    .filter(([k, v]) => typeof v === "number" && k !== "requested")
                    .map(([k, v]) => (
                      <div key={k} className="rounded-lg border p-3">
                        <div className="text-xl font-semibold tabular-nums">{k === "samples" || k === "golden_set" ? v : (v as number).toFixed(3)}</div>
                        <div className="text-xs text-muted-foreground">{titleCase(k)}</div>
                      </div>
                    ))}
                </div>
              )}
              {r.samples && r.status === "completed" && (
                <details className="mt-4 text-sm">
                  <summary className="cursor-pointer text-muted-foreground">Samples ({r.samples.length})</summary>
                  <div className="mt-3 space-y-3">
                    {r.samples.map((s, i) => (
                      <div key={i} className="rounded-lg border p-3">
                        <div className="font-medium">Q: {s.question}</div>
                        {s.reference && <div className="mt-1 text-muted-foreground">Reference: {s.reference}</div>}
                        <div className="mt-1">A: {s.answer}</div>
                        {s.scores && (
                          <div className="mt-2 flex flex-wrap gap-1">
                            {Object.entries(s.scores).map(([k, v]) => <Badge key={k} variant="outline">{titleCase(k)}: {v == null ? "—" : v.toFixed(2)}</Badge>)}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </details>
              )}
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}
