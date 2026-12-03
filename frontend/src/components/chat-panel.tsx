"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Bot, ExternalLink, FileText, Loader2, Send, Square, User } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/input";
import { DocumentViewer, type ViewerTarget } from "@/components/document-viewer";
import { api, streamChat, type Source } from "@/lib/api";
import { cn } from "@/lib/utils";

/** Turn "[2]" citation markers into links the markdown renderer hands to openCitation(). */
const linkCitations = (text: string) => text.replace(/\[(\d{1,2})\](?!\()/g, "[\\[$1\\]](#cite-$1)");

interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  sources?: Source[];
  error?: boolean;
}

const SUGGESTIONS = [
  "Summarize the key points",
  "What are the payment terms and deadlines?",
  "List all parties and their obligations",
  "Are there any compliance risks?",
];

export function ChatPanel({
  documentIds,
  conversationId: initialConversation,
  onConversation,
  className,
}: {
  documentIds: string[];
  conversationId?: string | null;
  onConversation?: (id: string) => void;
  className?: string;
}) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [conversationId, setConversationId] = useState<string | null>(initialConversation ?? null);
  const abortRef = useRef<AbortController | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const [viewer, setViewer] = useState<ViewerTarget | null>(null);
  const openSource = (s?: Source) =>
    s && setViewer({ documentId: s.document_id, page: s.page, highlight: s.text, label: s.filename });

  const ownIdRef = useRef<string | null>(null);

  useEffect(() => {
    // Ignore the echo of a conversation this panel just created (avoid clobbering the live stream)
    if (initialConversation && initialConversation === ownIdRef.current) return;
    setConversationId(initialConversation ?? null);
    if (!initialConversation) {
      setMessages([]);
      return;
    }
    api<{ messages: { role: "user" | "assistant"; content: string; sources: Source[] | null }[] }>(
      `/api/chat/conversations/${initialConversation}`,
    )
      .then((c) => setMessages(c.messages.map((m) => ({ role: m.role, content: m.content, sources: m.sources ?? undefined }))))
      .catch(() => setMessages([]));
  }, [initialConversation]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages]);

  async function send(text: string) {
    const message = text.trim();
    if (!message || busy) return;
    setInput("");
    setBusy(true);
    setMessages((m) => [...m, { role: "user", content: message }, { role: "assistant", content: "" }]);
    const update = (fn: (last: ChatMessage) => ChatMessage) =>
      setMessages((m) => [...m.slice(0, -1), fn(m[m.length - 1])]);
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      await streamChat(
        { message, conversation_id: conversationId, document_ids: documentIds },
        (e) => {
          if (e.type === "conversation") {
            ownIdRef.current = e.conversation_id;
            setConversationId(e.conversation_id);
            onConversation?.(e.conversation_id);
          } else if (e.type === "sources") update((l) => ({ ...l, sources: e.sources }));
          else if (e.type === "token") update((l) => ({ ...l, content: l.content + e.content }));
          else if (e.type === "done") update((l) => ({ ...l, content: e.answer || l.content, sources: e.sources }));
          else if (e.type === "error") update((l) => ({ ...l, content: e.message, error: true }));
        },
        controller.signal,
      );
    } catch (err) {
      if (!controller.signal.aborted) update((l) => ({ ...l, content: `Request failed: ${(err as Error).message}`, error: true }));
    } finally {
      setBusy(false);
      abortRef.current = null;
    }
  }

  return (
    <div className={cn("glass flex min-h-[520px] flex-col overflow-hidden rounded-xl", className)}>
      <div className="flex-1 space-y-5 overflow-y-auto p-4 md:p-6">
        {messages.length === 0 && (
          <div className="mx-auto max-w-md py-10 text-center">
            <span className="mx-auto grid h-14 w-14 place-items-center rounded-2xl bg-gradient-to-br from-indigo-500 via-violet-500 to-sky-500 text-white shadow-[0_10px_30px_-8px_rgb(99_102_241/0.7)]">
              <Bot className="h-7 w-7" />
            </span>
            <h3 className="mt-3 font-semibold">Ask anything about your documents</h3>
            <p className="mt-1 text-sm text-muted-foreground">
              Answers are grounded in {documentIds.length ? `${documentIds.length} selected document(s)` : "all documents"} with page citations.
            </p>
            <div className="mt-5 grid gap-2 sm:grid-cols-2">
              {SUGGESTIONS.map((s) => (
                <button key={s} onClick={() => send(s)} className="glass-subtle glass-hover rounded-xl px-3 py-2.5 text-left text-sm">
                  {s}
                </button>
              ))}
            </div>
          </div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={cn("flex gap-3", m.role === "user" && "flex-row-reverse")}>
            <div
              className={cn(
                "grid h-7 w-7 shrink-0 place-items-center rounded-full",
                m.role === "user" ? "glass-subtle" : "bg-gradient-to-br from-indigo-500 to-violet-600 text-white",
              )}
            >
              {m.role === "user" ? <User className="h-3.5 w-3.5" /> : <Bot className="h-3.5 w-3.5" />}
            </div>
            <div className={cn("min-w-0 max-w-[85%]", m.role === "user" && "text-right")}>
              <div
                className={cn(
                  "inline-block rounded-2xl px-4 py-2.5 text-left text-sm",
                  m.role === "user"
                    ? "rounded-tr-md bg-gradient-to-br from-indigo-500 to-violet-600 text-white shadow-[0_8px_20px_-10px_rgb(99_102_241/0.8)]"
                    : "glass-subtle rounded-tl-md",
                  m.error && "!border-red-500/30 !bg-red-500/10",
                )}
              >
                {m.role === "assistant" && !m.content ? (
                  <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
                ) : m.role === "assistant" ? (
                  <div className="prose-chat">
                    <ReactMarkdown
                      remarkPlugins={[remarkGfm]}
                      components={{
                        a: ({ href, children }) =>
                          href?.startsWith("#cite-") ? (
                            <button
                              type="button"
                              onClick={() => openSource(m.sources?.find((s) => s.index === Number(href.slice(6))))}
                              className="mx-0.5 rounded bg-primary/10 px-1 text-[11px] font-semibold text-primary hover:bg-primary/20"
                              title="Show this passage in the document"
                            >
                              {children}
                            </button>
                          ) : (
                            <a href={href} target="_blank" rel="noreferrer" className="text-primary underline">{children}</a>
                          ),
                      }}
                    >
                      {linkCitations(m.content)}
                    </ReactMarkdown>
                  </div>
                ) : (
                  <span className="whitespace-pre-wrap">{m.content}</span>
                )}
              </div>
              {m.sources && m.sources.length > 0 && m.content && (
                <details className="mt-2 text-xs">
                  <summary className="cursor-pointer text-muted-foreground hover:text-foreground">
                    {m.sources.length} sources
                  </summary>
                  <div className="mt-2 grid gap-2">
                    {m.sources.map((s) => (
                      <div key={s.index} className="glass-subtle glass-hover rounded-xl p-2.5">
                        <div className="flex items-center gap-1.5">
                          <button onClick={() => openSource(s)} className="flex min-w-0 flex-1 items-center gap-1.5 text-left font-medium hover:text-primary" title="Show the passage in the original document">
                            <span className="rounded bg-primary/10 px-1.5 text-primary">[{s.index}]</span>
                            <FileText className="h-3 w-3 shrink-0" />
                            <span className="truncate">{s.filename}</span>
                            {s.page && <span className="text-muted-foreground">· p.{s.page}</span>}
                          </button>
                          <Link href={`/documents/${s.document_id}`} className="text-muted-foreground hover:text-primary" aria-label="Open document details">
                            <ExternalLink className="h-3 w-3" />
                          </Link>
                        </div>
                        <button onClick={() => openSource(s)} className="mt-1 line-clamp-3 text-left text-muted-foreground">{s.text}</button>
                      </div>
                    ))}
                  </div>
                </details>
              )}
            </div>
          </div>
        ))}
        <div ref={endRef} />
      </div>
      <form
        className="flex gap-2 border-t border-foreground/[0.07] bg-white/20 p-3 dark:bg-white/[0.02]"
        onSubmit={(e) => {
          e.preventDefault();
          send(input);
        }}
      >
        <Textarea
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              send(input);
            }
          }}
          placeholder="Ask a question… (Shift+Enter for a new line)"
          className="min-h-[42px] resize-none"
          rows={1}
        />
        {busy ? (
          <Button type="button" variant="outline" size="icon" onClick={() => abortRef.current?.abort()} aria-label="Stop">
            <Square />
          </Button>
        ) : (
          <Button type="submit" size="icon" disabled={!input.trim()} aria-label="Send">
            <Send />
          </Button>
        )}
      </form>
      {viewer && <DocumentViewer target={viewer} onClose={() => setViewer(null)} />}
    </div>
  );
}
