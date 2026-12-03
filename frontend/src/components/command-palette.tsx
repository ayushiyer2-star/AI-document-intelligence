"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { CornerDownLeft, FileText, MessageSquarePlus, Search, Upload } from "lucide-react";
import { api, type DocumentSummary } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { NAV_ITEMS } from "@/lib/nav";
import { cn, titleCase } from "@/lib/utils";

interface Item {
  id: string;
  group: string;
  label: string;
  hint?: string;
  icon: React.ElementType;
  run: () => void;
}

export function CommandPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const router = useRouter();
  const { me, can } = useAuth();
  const [query, setQuery] = useState("");
  const [docs, setDocs] = useState<DocumentSummary[]>([]);
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (open) {
      setQuery("");
      setActive(0);
      setTimeout(() => inputRef.current?.focus(), 10);
    }
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const t = setTimeout(() => {
      api<{ items: DocumentSummary[] }>(`/api/documents?limit=6${query ? `&q=${encodeURIComponent(query)}` : ""}`)
        .then((r) => setDocs(r.items))
        .catch(() => setDocs([]));
    }, 150);
    return () => clearTimeout(t);
  }, [query, open]);

  const items = useMemo<Item[]>(() => {
    const go = (href: string) => () => {
      router.push(href);
      onClose();
    };
    const q = query.toLowerCase();
    const actions: Item[] = [
      ...(can("documents:write") ? [{ id: "upload", group: "Actions", label: "Upload documents", icon: Upload, run: go("/documents?upload=1") }] : []),
      { id: "chat", group: "Actions", label: "New AI chat", icon: MessageSquarePlus, run: go("/chat") },
      ...(query ? [{ id: "search", group: "Actions", label: `Search content for “${query}”`, icon: Search, run: go(`/search?q=${encodeURIComponent(query)}`) }] : []),
    ];
    const pages: Item[] = NAV_ITEMS.filter((n) => !n.permission || !me || can(n.permission))
      .filter((n) => !q || n.label.toLowerCase().includes(q) || n.description.toLowerCase().includes(q))
      .map((n) => ({ id: n.href, group: "Navigate", label: n.label, hint: n.description, icon: n.icon, run: go(n.href) }));
    const documents: Item[] = docs.map((d) => ({
      id: d.id,
      group: "Documents",
      label: d.filename,
      hint: titleCase(d.doc_type),
      icon: FileText,
      run: go(`/documents/${d.id}`),
    }));
    return [...actions.filter((a) => !q || a.id === "search" || a.label.toLowerCase().includes(q)), ...pages, ...documents];
  }, [query, docs, router, onClose, can, me]);

  useEffect(() => setActive(0), [query]);

  if (!open) return null;

  let lastGroup = "";
  return (
    <div className="fixed inset-0 z-[90] flex items-start justify-center bg-black/20 px-4 pt-[12vh] backdrop-blur-sm dark:bg-black/50" onClick={onClose}>
      <div
        className="glass-strong animate-fade-up w-full max-w-xl overflow-hidden rounded-2xl"
        role="dialog"
        aria-modal="true"
        aria-label="Command palette"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-3 border-b border-foreground/10 px-4">
          <Search className="h-4 w-4 text-muted-foreground" />
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") onClose();
              else if (e.key === "ArrowDown") {
                e.preventDefault();
                setActive((a) => Math.min(a + 1, items.length - 1));
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setActive((a) => Math.max(a - 1, 0));
              } else if (e.key === "Enter") items[active]?.run();
            }}
            placeholder="Search documents, pages and actions…"
            className="h-14 flex-1 bg-transparent text-[15px] outline-none placeholder:text-muted-foreground"
          />
          <kbd className="rounded border border-foreground/15 px-1.5 py-0.5 text-[10px] text-muted-foreground">ESC</kbd>
        </div>
        <div className="max-h-[50vh] overflow-y-auto p-2">
          {items.length === 0 && <p className="p-6 text-center text-sm text-muted-foreground">No results</p>}
          {items.map((it, i) => {
            const header = it.group !== lastGroup ? it.group : null;
            lastGroup = it.group;
            const Icon = it.icon;
            return (
              <div key={`${it.group}-${it.id}`}>
                {header && <div className="px-2 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">{header}</div>}
                <button
                  onMouseEnter={() => setActive(i)}
                  onClick={it.run}
                  className={cn(
                    "flex w-full items-center gap-3 rounded-lg px-2.5 py-2 text-left text-sm",
                    i === active && "bg-white/70 dark:bg-white/[0.08]",
                  )}
                >
                  <span className="grid h-7 w-7 shrink-0 place-items-center rounded-md bg-primary/10 text-primary">
                    <Icon className="h-3.5 w-3.5" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium">{it.label}</span>
                    {it.hint && <span className="block truncate text-xs text-muted-foreground">{it.hint}</span>}
                  </span>
                  {i === active && <CornerDownLeft className="h-3.5 w-3.5 text-muted-foreground" />}
                </button>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
