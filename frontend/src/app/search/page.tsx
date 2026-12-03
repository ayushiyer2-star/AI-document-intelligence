"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { FileText, Loader2, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/page-header";
import { api } from "@/lib/api";

interface Hit {
  document_id: string;
  filename: string;
  page: number | null;
  score: number;
  text: string;
  highlights: string[];
}

function Highlight({ html }: { html: string }) {
  // Elasticsearch wraps matches in <em>; render only that tag, escape everything else
  const parts = html.split(/(<em>.*?<\/em>)/g);
  return (
    <>
      {parts.map((p, i) =>
        p.startsWith("<em>") ? (
          <mark key={i} className="rounded bg-amber-300/40 px-0.5 text-foreground">
            {p.slice(4, -5)}
          </mark>
        ) : (
          <span key={i}>{p}</span>
        ),
      )}
    </>
  );
}

export default function SearchPage() {
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<Hit[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Deep link from the command palette: /search?q=...
  useEffect(() => {
    const q = new URLSearchParams(window.location.search).get("q");
    if (q) {
      setQuery(q);
      execute(q);
    }
  }, []);

  async function run(e: React.FormEvent) {
    e.preventDefault();
    execute(query);
  }

  async function execute(query: string) {
    if (!query.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api<{ results: Hit[] }>("/api/search", { method: "POST", body: JSON.stringify({ query, top_k: 20 }) });
      setHits(r.results);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader title="Search" description="Hybrid semantic (Qdrant) + keyword (Elasticsearch) search with rank fusion" />
      <form onSubmit={run} className="flex gap-2">
        <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="e.g. termination notice period, invoice INV-2041, data retention" className="h-10" />
        <Button type="submit" className="h-10" disabled={busy}>
          {busy ? <Loader2 className="animate-spin" /> : <Search />} Search
        </Button>
      </form>
      {error && <p className="mt-3 text-sm text-destructive">{error}</p>}
      <div className="mt-6 space-y-3">
        {hits?.length === 0 && <p className="text-sm text-muted-foreground">No results.</p>}
        {hits?.map((h, i) => (
          <Card key={`${h.document_id}-${i}`}>
            <CardContent className="p-4">
              <div className="flex items-center justify-between gap-3">
                <Link href={`/documents/${h.document_id}`} className="flex min-w-0 items-center gap-1.5 font-medium hover:text-primary">
                  <FileText className="h-4 w-4 shrink-0" />
                  <span className="truncate">{h.filename}</span>
                  {h.page && <span className="text-sm font-normal text-muted-foreground">· page {h.page}</span>}
                </Link>
                <span className="text-xs tabular-nums text-muted-foreground">score {h.score.toFixed(4)}</span>
              </div>
              <p className="mt-2 text-sm text-muted-foreground">
                {h.highlights.length ? h.highlights.map((x, j) => <span key={j}>… <Highlight html={x} /> </span>) : h.text.slice(0, 360) + "…"}
              </p>
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}
