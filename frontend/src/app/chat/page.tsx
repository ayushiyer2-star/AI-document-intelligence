"use client";

import { useCallback, useEffect, useState } from "react";
import { MessageSquarePlus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ChatPanel } from "@/components/chat-panel";
import { PageHeader } from "@/components/page-header";
import { api, type DocumentSummary } from "@/lib/api";
import { cn, titleCase } from "@/lib/utils";

interface Conversation {
  id: string;
  title: string;
  document_ids: string[];
  created_at: string;
}

export default function ChatPage() {
  const [docs, setDocs] = useState<DocumentSummary[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [filter, setFilter] = useState("");
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [active, setActive] = useState<string | null>(null);

  const loadConversations = useCallback(() => {
    api<Conversation[]>("/api/chat/conversations").then(setConversations).catch(() => {});
  }, []);

  useEffect(() => {
    api<{ items: DocumentSummary[] }>("/api/documents?status=completed&limit=200").then((r) => setDocs(r.items)).catch(() => {});
    loadConversations();
  }, [loadConversations]);

  function open(c: Conversation | null) {
    setActive(c?.id ?? null);
    setSelected(c?.document_ids ?? []);
  }

  async function remove(id: string) {
    await api(`/api/chat/conversations/${id}`, { method: "DELETE" });
    if (active === id) open(null);
    loadConversations();
  }

  const visible = docs.filter((d) => d.filename.toLowerCase().includes(filter.toLowerCase()));

  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader title="AI Document Chat" description="Ask questions across your documents — answers cite their sources">
        <Button variant="outline" onClick={() => open(null)}>
          <MessageSquarePlus /> New chat
        </Button>
      </PageHeader>
      <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
        <div className="space-y-4">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-sm">Scope ({selected.length ? `${selected.length} selected` : "all documents"})</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              <Input placeholder="Filter…" value={filter} onChange={(e) => setFilter(e.target.value)} className="h-8" />
              <div className="max-h-64 space-y-1 overflow-y-auto">
                {visible.length === 0 && <p className="text-xs text-muted-foreground">No processed documents.</p>}
                {visible.map((d) => (
                  <label key={d.id} className="flex cursor-pointer items-start gap-2 rounded-md p-1.5 text-sm hover:bg-muted">
                    <input
                      type="checkbox"
                      className="mt-0.5 accent-[hsl(var(--primary))]"
                      checked={selected.includes(d.id)}
                      onChange={(e) => setSelected(e.target.checked ? [...selected, d.id] : selected.filter((x) => x !== d.id))}
                    />
                    <span className="min-w-0">
                      <span className="block truncate">{d.filename}</span>
                      <span className="text-xs text-muted-foreground">{titleCase(d.doc_type)}</span>
                    </span>
                  </label>
                ))}
              </div>
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-sm">Conversations</CardTitle>
            </CardHeader>
            <CardContent className="max-h-72 space-y-1 overflow-y-auto">
              {conversations.length === 0 && <p className="text-xs text-muted-foreground">No conversations yet.</p>}
              {conversations.map((c) => (
                <div key={c.id} className={cn("group flex items-center gap-1 rounded-md hover:bg-muted", active === c.id && "bg-accent")}>
                  <button onClick={() => open(c)} className="min-w-0 flex-1 truncate p-1.5 text-left text-sm">
                    {c.title}
                  </button>
                  <button onClick={() => remove(c.id)} className="p-1.5 text-muted-foreground opacity-0 hover:text-destructive group-hover:opacity-100" aria-label="Delete conversation">
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
            </CardContent>
          </Card>
        </div>
        <ChatPanel
          key={active ?? "new"}
          documentIds={selected}
          conversationId={active}
          onConversation={() => loadConversations()}
          className="h-[calc(100vh-10rem)]"
        />
      </div>
    </div>
  );
}
