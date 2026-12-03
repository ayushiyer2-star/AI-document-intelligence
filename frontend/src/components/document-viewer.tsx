"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import Link from "next/link";
import { ChevronLeft, ChevronRight, ExternalLink, Loader2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { api, fileBuffer, fileUrl, type DocumentDetail } from "@/lib/api";

export interface ViewerTarget {
  documentId: string;
  page?: number | null;
  highlight?: string | null;
  label?: string;
}

const norm = (s: string) => s.toLowerCase().replace(/[^a-z0-9%$.,]+/g, " ").replace(/\s+/g, " ").trim();

/** Find the page whose extracted text contains the passage (used when a citation has no page number). */
function locatePage(doc: DocumentDetail, highlight?: string | null): number {
  if (!highlight || !doc.pages?.length) return 1;
  const probe = norm(highlight).slice(0, 80);
  const hit = doc.pages.find((p) => norm(p.text).includes(probe));
  return hit?.page ?? 1;
}

function TextPage({ text, highlight }: { text: string; highlight?: string | null }) {
  const ref = useRef<HTMLElement>(null);
  const parts = useMemo(() => {
    if (!highlight) return [text, "", ""];
    const i = text.toLowerCase().indexOf(highlight.trim().toLowerCase().slice(0, 120));
    if (i < 0) return [text, "", ""];
    const len = Math.min(highlight.trim().length, text.length - i);
    return [text.slice(0, i), text.slice(i, i + len), text.slice(i + len)];
  }, [text, highlight]);
  useEffect(() => ref.current?.scrollIntoView({ block: "center", behavior: "smooth" }), [parts]);
  return (
    <pre className="whitespace-pre-wrap p-6 font-sans text-sm leading-relaxed">
      {parts[0]}
      {parts[1] && <mark ref={ref} className="rounded bg-amber-300/50 px-0.5 text-foreground">{parts[1]}</mark>}
      {parts[2]}
    </pre>
  );
}

function PdfPage({ data, page, highlight, onPages }: { data: ArrayBuffer; page: number; highlight?: string | null; onPages: (n: number) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [rects, setRects] = useState<{ left: number; top: number; width: number; height: number }[]>([]);
  const [busy, setBusy] = useState(true);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setBusy(true);
      const pdfjs = await import("pdfjs-dist");
      pdfjs.GlobalWorkerOptions.workerSrc = new URL("pdfjs-dist/build/pdf.worker.min.mjs", import.meta.url).toString();
      const pdf = await pdfjs.getDocument({ data: data.slice(0) }).promise;
      if (cancelled) return;
      onPages(pdf.numPages);
      const p = await pdf.getPage(Math.min(Math.max(1, page), pdf.numPages));
      const width = (box.current?.clientWidth ?? 800) - 32;
      const viewport = p.getViewport({ scale: width / p.getViewport({ scale: 1 }).width });
      const c = canvas.current!;
      const dpr = window.devicePixelRatio || 1;
      c.width = viewport.width * dpr;
      c.height = viewport.height * dpr;
      c.style.width = `${viewport.width}px`;
      c.style.height = `${viewport.height}px`;
      await p.render({ canvasContext: c.getContext("2d")!, viewport, transform: dpr !== 1 ? [dpr, 0, 0, dpr, 0, 0] : undefined }).promise;
      // Highlight text runs that belong to the cited passage
      const target = highlight ? norm(highlight) : "";
      const found: typeof rects = [];
      if (target) {
        const tc = await p.getTextContent();
        const head = target.slice(0, 24), tail = target.slice(-24);
        const matches = (s: string) =>
          (target.includes(s) && !(s.length < 10 && target.length > 40 && s.split(" ").length < 2)) || // line fully inside the passage
          (target.length >= 8 && s.includes(target)) || // short quote inside one line
          (target.length >= 30 && s.length >= 20 && (s.includes(head) || s.includes(tail))); // first/last line of the passage
        for (const item of tc.items as { str: string; transform: number[]; width: number }[]) {
          const s = norm(item.str ?? "");
          if (s.length < 4 || !matches(s)) continue;
          const tx = pdfjs.Util.transform(viewport.transform, item.transform);
          const h = Math.hypot(tx[2], tx[3]);
          found.push({ left: tx[4], top: tx[5] - h, width: item.width * viewport.scale, height: h * 1.15 });
        }
      }
      if (!cancelled) {
        setRects(found);
        setBusy(false);
        if (found.length) setTimeout(() => box.current?.querySelector("[data-hl]")?.scrollIntoView({ block: "center", behavior: "smooth" }), 50);
      }
    })().catch(() => !cancelled && setBusy(false));
    return () => { cancelled = true; };
  }, [data, page, highlight, onPages]);

  return (
    <div ref={box} className="relative p-4">
      {busy && <div className="absolute inset-0 grid place-items-center"><Loader2 className="h-6 w-6 animate-spin text-muted-foreground" /></div>}
      <div className="relative mx-auto w-fit overflow-hidden rounded-lg bg-white shadow-lg">
        <canvas ref={canvas} />
        {rects.map((r, i) => (
          <div key={i} data-hl={i === 0 ? "1" : undefined} className="pointer-events-none absolute rounded-sm bg-amber-300/45 mix-blend-multiply ring-1 ring-amber-500/40"
            style={{ left: r.left - 2, top: r.top - 1, width: r.width + 4, height: r.height + 2 }} />
        ))}
      </div>
    </div>
  );
}

export function DocumentViewer({ target, onClose }: { target: ViewerTarget; onClose: () => void }) {
  const [doc, setDoc] = useState<DocumentDetail | null>(null);
  const [buffer, setBuffer] = useState<ArrayBuffer | null>(null);
  const [imgUrl, setImgUrl] = useState<string | null>(null);
  const [page, setPage] = useState(target.page ?? 1);
  const [pages, setPages] = useState(1);
  const [error, setError] = useState<string | null>(null);
  const [loadingFile, setLoadingFile] = useState(false);

  useEffect(() => {
    let url: string | null = null;
    setDoc(null); setBuffer(null); setImgUrl(null); setError(null); setLoadingFile(false);
    api<DocumentDetail>(`/api/documents/${target.documentId}`)
      .then(async (d) => {
        const isPdf = d.content_type === "application/pdf" || d.filename.toLowerCase().endsWith(".pdf");
        const isImage = d.content_type.startsWith("image/");
        setLoadingFile(isPdf || isImage); // spinner instead of a flash of plain text while the original downloads
        setDoc(d);
        setPage(target.page ?? locatePage(d, target.highlight));
        setPages(d.page_count || d.pages?.length || 1);
        try {
          if (isPdf) setBuffer(await fileBuffer(d.id));
          else if (isImage) setImgUrl((url = await fileUrl(d.id)));
        } catch {
          // original unavailable (e.g. quarantined) → fall back to the extracted text
        } finally {
          setLoadingFile(false);
        }
      })
      .catch((e) => setError(e.message));
    return () => { if (url) URL.revokeObjectURL(url); };
  }, [target]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const pageText = doc?.pages?.find((p) => p.page === page)?.text ?? doc?.pages?.[0]?.text ?? "";
  // Portal to <body>: glass ancestors use backdrop-filter, which would otherwise trap a fixed overlay
  return createPortal(
    <div className="fixed inset-0 z-[80] flex justify-end bg-black/20 backdrop-blur-[2px] dark:bg-black/40" onClick={onClose}>
      <aside className="glass-strong animate-fade-up flex h-full w-full max-w-[880px] flex-col" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Document viewer">
        <header className="flex items-center gap-2 border-b border-foreground/10 p-3">
          <div className="min-w-0 flex-1">
            <div className="truncate text-sm font-semibold">{doc?.filename ?? target.label ?? "Loading…"}</div>
            <div className="text-xs text-muted-foreground">{target.highlight ? "Cited passage highlighted" : "Original document"}</div>
          </div>
          <div className="flex items-center gap-1 text-xs">
            <Button size="icon" variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)} aria-label="Previous page"><ChevronLeft /></Button>
            <span className="tabular-nums">Page {page} / {pages}</span>
            <Button size="icon" variant="ghost" disabled={page >= pages} onClick={() => setPage(page + 1)} aria-label="Next page"><ChevronRight /></Button>
          </div>
          <Button asChild size="sm" variant="secondary"><Link href={`/documents/${target.documentId}`}><ExternalLink /> Details</Link></Button>
          <Button size="icon" variant="ghost" onClick={onClose} aria-label="Close viewer"><X /></Button>
        </header>
        <div className="flex-1 overflow-y-auto">
          {error && <p className="p-6 text-sm text-destructive">{error}</p>}
          {((!doc && !error) || loadingFile) && <div className="grid h-40 place-items-center"><Loader2 className="h-6 w-6 animate-spin text-muted-foreground" /></div>}
          {doc && buffer && <PdfPage data={buffer} page={page} highlight={target.highlight} onPages={setPages} />}
          {doc && imgUrl && (
            <div className="p-4">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={imgUrl} alt={doc.filename} className="mx-auto max-w-full rounded-lg shadow-lg" />
              {target.highlight && <p className="mt-3 text-xs text-muted-foreground">Scanned image — the cited OCR text is highlighted below.</p>}
              {target.highlight && <TextPage text={pageText} highlight={target.highlight} />}
            </div>
          )}
          {doc && !buffer && !imgUrl && !loadingFile && <TextPage text={pageText} highlight={target.highlight} />}
        </div>
      </aside>
    </div>,
    document.body,
  );
}
