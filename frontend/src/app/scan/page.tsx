"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Camera, ChevronLeft, ChevronRight, ImagePlus, Loader2, ScanLine, Trash2, Upload, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState, PageHeader } from "@/components/page-header";
import { useToast } from "@/components/toaster";
import { uploadForm, type DocumentSummary } from "@/lib/api";

interface ScanPage {
  id: string;
  blob: Blob;
  url: string;
}

const MAX_SIDE = 2400;
const MAX_PAGES = 30;

/** Downscale big phone photos before upload (a 12 MP photo is ~5 MB; 2400 px JPEG is ~600 KB and plenty for OCR). */
async function shrink(source: Blob | HTMLVideoElement): Promise<Blob> {
  let w: number, h: number, draw: CanvasImageSource;
  if (source instanceof Blob) {
    const bmp = await createImageBitmap(source);
    w = bmp.width; h = bmp.height; draw = bmp;
  } else {
    w = source.videoWidth; h = source.videoHeight; draw = source;
  }
  const k = Math.min(1, MAX_SIDE / Math.max(w, h));
  const c = document.createElement("canvas");
  c.width = Math.round(w * k);
  c.height = Math.round(h * k);
  c.getContext("2d")!.drawImage(draw, 0, 0, c.width, c.height);
  return new Promise((resolve, reject) => c.toBlob((b) => (b ? resolve(b) : reject(new Error("Could not encode image"))), "image/jpeg", 0.88));
}

export default function ScanPageView() {
  const toast = useToast();
  const router = useRouter();
  const video = useRef<HTMLVideoElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const [stream, setStream] = useState<MediaStream | null>(null);
  const [pages, setPages] = useState<ScanPage[]>([]);
  const [crop, setCrop] = useState(true);
  const [busy, setBusy] = useState(false);
  const [flash, setFlash] = useState(false);
  // Decided after mount so server and client render the same markup
  const [canUseCamera, setCanUseCamera] = useState(false);
  useEffect(() => setCanUseCamera(window.isSecureContext && !!navigator.mediaDevices?.getUserMedia), []);

  // Release camera + object URLs when leaving the page
  const pagesRef = useRef(pages);
  useEffect(() => { pagesRef.current = pages; }, [pages]);
  useEffect(() => () => pagesRef.current.forEach((p) => URL.revokeObjectURL(p.url)), []);
  useEffect(() => () => stream?.getTracks().forEach((t) => t.stop()), [stream]);
  useEffect(() => {
    if (video.current && stream) video.current.srcObject = stream;
  }, [stream]);

  function add(blobs: Blob[]) {
    if (pages.length + blobs.length > MAX_PAGES) toast({ kind: "error", title: `Up to ${MAX_PAGES} pages per scan` });
    setPages((prev) => {
      const room = MAX_PAGES - prev.length;
      // crypto.randomUUID is missing on insecure (plain-HTTP) phone connections
      return [...prev, ...blobs.slice(0, room).map((blob) => ({ id: `${Date.now()}-${Math.random().toString(36).slice(2)}`, blob, url: URL.createObjectURL(blob) }))];
    });
  }

  async function openCamera() {
    try {
      setStream(await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" }, width: { ideal: 3840 }, height: { ideal: 2160 } }, audio: false }));
    } catch (e) {
      toast({ kind: "error", title: "Camera unavailable", description: (e as Error).message + " — use “Take or choose photos” instead." });
    }
  }
  function closeCamera() {
    stream?.getTracks().forEach((t) => t.stop());
    setStream(null);
  }
  async function snap() {
    if (!video.current?.videoWidth) return;
    setFlash(true);
    setTimeout(() => setFlash(false), 120);
    add([await shrink(video.current)]);
  }
  async function onFiles(list: FileList | null) {
    if (!list?.length) return;
    const imgs = Array.from(list).filter((f) => f.type.startsWith("image/"));
    add(await Promise.all(imgs.map((f) => shrink(f).catch(() => f))));
    if (picker.current) picker.current.value = "";
  }
  function move(i: number, d: -1 | 1) {
    setPages((p) => {
      const n = [...p];
      [n[i], n[i + d]] = [n[i + d], n[i]];
      return n;
    });
  }
  function remove(i: number) {
    setPages((p) => {
      URL.revokeObjectURL(p[i].url);
      return p.filter((_, j) => j !== i);
    });
  }

  async function submit() {
    setBusy(true);
    try {
      const form = new FormData();
      pages.forEach((p, i) => form.append("files", p.blob, `page-${String(i + 1).padStart(2, "0")}.jpg`));
      const r = await uploadForm<{ document: DocumentSummary; duplicate: boolean }>(`/api/documents/scan?crop=${crop}`, form);
      closeCamera();
      toast({ kind: "success", title: "Scan uploaded", description: `${pages.length} page${pages.length === 1 ? "" : "s"} → ${r.document.filename}. OCR and analysis are running.` });
      router.push(`/documents/${r.document.id}`);
    } catch (e) {
      toast({ kind: "error", title: "Upload failed", description: (e as Error).message });
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader eyebrow="Workspace" title="Scan"
        description="Photograph paper documents with your phone or webcam. Pages are auto-cropped, straightened, combined into one PDF and sent through OCR and analysis." />

      <input ref={picker} type="file" accept="image/*" capture="environment" multiple hidden onChange={(e) => onFiles(e.target.files)} />

      <div className="grid gap-4 lg:grid-cols-[3fr_2fr]">
        <Card className="overflow-hidden">
          {stream ? (
            <div className="relative bg-black">
              <video ref={video} autoPlay playsInline muted className="max-h-[70vh] w-full object-contain" />
              <div className="pointer-events-none absolute inset-[8%] rounded-xl border-2 border-dashed border-white/70" aria-hidden />
              {flash && <div className="absolute inset-0 bg-white/70" aria-hidden />}
              <div className="absolute inset-x-0 bottom-0 flex items-center justify-between gap-2 bg-gradient-to-t from-black/70 to-transparent p-4">
                <Button variant="secondary" size="sm" onClick={closeCamera}><X /> Close</Button>
                <button onClick={snap} aria-label="Capture page"
                  className="grid h-16 w-16 place-items-center rounded-full border-4 border-white bg-white/30 transition-transform active:scale-90">
                  <span className="h-11 w-11 rounded-full bg-white" />
                </button>
                <span className="w-20 text-right text-sm font-medium text-white tabular-nums">{pages.length} page{pages.length === 1 ? "" : "s"}</span>
              </div>
            </div>
          ) : (
            <CardContent className="p-0">
              <EmptyState icon={ScanLine} title="Capture pages"
                description="Lay the page flat on a contrasting surface with all four corners visible. Good light, no glare.">
                <div className="flex flex-wrap justify-center gap-2">
                  {canUseCamera && <Button onClick={openCamera}><Camera /> Open camera</Button>}
                  <Button variant={canUseCamera ? "secondary" : "default"} onClick={() => picker.current?.click()}><ImagePlus /> Take or choose photos</Button>
                </div>
                {!canUseCamera && <p className="mt-3 max-w-sm text-xs text-muted-foreground">Live camera needs HTTPS (or localhost). On a phone over plain HTTP, “Take or choose photos” opens the native camera instead.</p>}
              </EmptyState>
            </CardContent>
          )}
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Pages ({pages.length})</CardTitle>
            <CardDescription>Reorder with the arrows. Each photo becomes one PDF page.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {pages.length === 0 ? (
              <p className="py-6 text-center text-sm text-muted-foreground">No pages yet.</p>
            ) : (
              <ol className="grid grid-cols-3 gap-2">
                {pages.map((p, i) => (
                  <li key={p.id} className="glass-subtle group relative overflow-hidden rounded-lg">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={p.url} alt={`Page ${i + 1}`} className="aspect-[3/4] w-full object-cover" />
                    <span className="absolute left-1 top-1 rounded bg-black/60 px-1.5 text-xs font-medium text-white tabular-nums">{i + 1}</span>
                    <div className="absolute inset-x-0 bottom-0 flex justify-between bg-black/50 p-0.5">
                      <button className="rounded p-1 text-white disabled:opacity-30" disabled={i === 0} onClick={() => move(i, -1)} aria-label={`Move page ${i + 1} earlier`}><ChevronLeft className="h-4 w-4" /></button>
                      <button className="rounded p-1 text-white hover:text-red-300" onClick={() => remove(i)} aria-label={`Remove page ${i + 1}`}><Trash2 className="h-4 w-4" /></button>
                      <button className="rounded p-1 text-white disabled:opacity-30" disabled={i === pages.length - 1} onClick={() => move(i, 1)} aria-label={`Move page ${i + 1} later`}><ChevronRight className="h-4 w-4" /></button>
                    </div>
                  </li>
                ))}
              </ol>
            )}
            {stream && <Button variant="secondary" size="sm" className="w-full" onClick={() => picker.current?.click()}><ImagePlus /> Add photos from device</Button>}
            {!stream && pages.length > 0 && <Button variant="secondary" size="sm" className="w-full" onClick={() => picker.current?.click()}><ImagePlus /> Add more pages</Button>}
            <label className="flex items-start gap-2 text-sm">
              <input type="checkbox" className="mt-1" checked={crop} onChange={(e) => setCrop(e.target.checked)} />
              <span>Auto-crop and straighten<span className="block text-xs text-muted-foreground">Detects the page edges with OpenCV and removes the background. Turn off for receipts on cluttered backgrounds.</span></span>
            </label>
            <Button className="w-full" disabled={!pages.length || busy} onClick={submit}>
              {busy ? <Loader2 className="animate-spin" /> : <Upload />} Create PDF &amp; analyse
            </Button>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
