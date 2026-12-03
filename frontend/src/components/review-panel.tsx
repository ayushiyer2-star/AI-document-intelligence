"use client";

import { useCallback, useEffect, useState } from "react";
import { AlarmClock, Check, CircleDashed, Clock, Loader2, MessageSquare, Send, Trash2, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { NativeSelect, Textarea } from "@/components/ui/input";
import { useToast } from "@/components/toaster";
import { api, type Approval, type ApprovalStep, type CommentItem } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn, formatDate, titleCase } from "@/lib/utils";

const CHAINS: Record<string, string[]> = { "Analyst → Admin": ["analyst", "admin"], "Admin only": ["admin"], "Analyst only": ["analyst"], "Analyst → Admin → Admin": ["analyst", "admin", "admin"] };

const STEP_ICON: Record<ApprovalStep["status"], { icon: React.ElementType; color: string }> = {
  approved: { icon: Check, color: "var(--status-good)" },
  rejected: { icon: X, color: "var(--status-critical)" },
  pending: { icon: Clock, color: "var(--status-warning)" },
  waiting: { icon: CircleDashed, color: "hsl(var(--muted-foreground))" },
  skipped: { icon: CircleDashed, color: "hsl(var(--muted-foreground))" },
};

/** Visual chain: one chip per step with status icon + label (never colour alone). */
export function ApprovalSteps({ steps }: { steps: ApprovalStep[] }) {
  return (
    <ol className="flex flex-wrap items-center gap-2">
      {steps.map((s, i) => {
        const m = STEP_ICON[s.status];
        return (
          <li key={i} className="flex items-center gap-2">
            {i > 0 && <span className="h-px w-5 bg-foreground/20" aria-hidden />}
            <span className="glass-subtle inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs" title={s.comment || undefined}>
              <m.icon className="h-3.5 w-3.5" style={{ color: m.color }} aria-hidden />
              <span className="font-medium">{titleCase(s.role)}</span>
              <span className="text-muted-foreground">{s.status === "waiting" ? "waiting" : s.decided_by ? `${s.status} by ${s.decided_by}` : s.status}</span>
            </span>
          </li>
        );
      })}
    </ol>
  );
}

export function ApprovalCard({ a, onChange, showDoc }: { a: Approval; onChange: () => void; showDoc?: boolean }) {
  const toast = useToast();
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const { me } = useAuth();

  async function act(path: string, body?: object, ok = "Saved") {
    setBusy(true);
    try {
      await api(path, { method: "POST", body: body ? JSON.stringify(body) : undefined });
      toast({ kind: "success", title: ok });
      setComment("");
      onChange();
    } catch (e) {
      toast({ kind: "error", title: "Action failed", description: (e as Error).message });
    } finally {
      setBusy(false);
    }
  }

  const statusVariant = a.status === "approved" ? "success" : a.status === "rejected" ? "danger" : a.status === "cancelled" ? "secondary" : a.overdue ? "danger" : "warning";
  return (
    <div className="glass-subtle space-y-3 rounded-xl p-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{showDoc && a.filename ? a.filename : a.title}</span>
        <Badge variant={statusVariant}>{a.overdue ? "Overdue" : titleCase(a.status)}</Badge>
        <span className="ml-auto text-xs text-muted-foreground">
          Requested by {a.requested_by} · {formatDate(a.created_at)}
          {a.due_at && a.status === "pending" && <> · <AlarmClock className="inline h-3 w-3" /> due {formatDate(a.due_at)}</>}
        </span>
      </div>
      {a.note && <p className="text-sm text-muted-foreground">{a.note}</p>}
      <ApprovalSteps steps={a.steps} />
      {a.can_decide && (
        <div className="flex flex-wrap items-end gap-2">
          <Textarea className="min-h-[38px] flex-1" rows={1} placeholder="Comment (optional)" value={comment} onChange={(e) => setComment(e.target.value)} />
          <Button size="sm" disabled={busy} onClick={() => act(`/api/approvals/${a.id}/decide`, { decision: "approve", comment }, "Approved")}><Check /> Approve</Button>
          <Button size="sm" variant="destructive" disabled={busy} onClick={() => act(`/api/approvals/${a.id}/decide`, { decision: "reject", comment }, "Rejected")}><X /> Reject</Button>
        </div>
      )}
      {a.status === "pending" && (a.requested_by === me?.username || me?.roles.includes("admin")) && (
        <Button size="sm" variant="ghost" disabled={busy} onClick={() => act(`/api/approvals/${a.id}/cancel`, undefined, "Approval cancelled")}>Cancel request</Button>
      )}
    </div>
  );
}

/** Review tab on the document page: approval chain + discussion thread. */
export function ReviewPanel({ documentId, onChanged }: { documentId: string; onChanged?: () => void }) {
  const toast = useToast();
  const { me, can } = useAuth();
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [comments, setComments] = useState<CommentItem[]>([]);
  const [chain, setChain] = useState("Analyst → Admin");
  const [due, setDue] = useState(48);
  const [note, setNote] = useState("");
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const [a, c] = await Promise.all([
      api<Approval[]>(`/api/documents/${documentId}/approvals`),
      api<CommentItem[]>(`/api/documents/${documentId}/comments`),
    ]);
    setApprovals(a);
    setComments(c);
  }, [documentId]);

  useEffect(() => {
    load().catch(() => {});
  }, [load]);

  const changed = () => { load(); onChanged?.(); };
  const pending = approvals.find((a) => a.status === "pending");

  async function requestApproval() {
    setBusy(true);
    try {
      await api("/api/approvals", { method: "POST", body: JSON.stringify({ document_id: documentId, chain: CHAINS[chain], due_hours: due, note }) });
      toast({ kind: "success", title: "Approval requested", description: CHAINS[chain].map(titleCase).join(" → ") });
      setNote("");
      changed();
    } catch (e) {
      toast({ kind: "error", title: "Couldn't request approval", description: (e as Error).message });
    } finally {
      setBusy(false);
    }
  }

  async function postComment() {
    if (!body.trim()) return;
    try {
      await api(`/api/documents/${documentId}/comments`, { method: "POST", body: JSON.stringify({ body }) });
      setBody("");
      load();
    } catch (e) {
      toast({ kind: "error", title: "Comment failed", description: (e as Error).message });
    }
  }

  return (
    <div className="grid gap-4 lg:grid-cols-[3fr_2fr]">
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Approval</CardTitle>
          <CardDescription>Route this document through one or more reviewers with a due date. Slack/Teams are notified when configured.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {approvals.length === 0 && <p className="text-sm text-muted-foreground">No approval requested yet.</p>}
          {approvals.map((a) => <ApprovalCard key={a.id} a={a} onChange={changed} />)}
          {!pending && can("approvals:request") && (
            <div className="glass-subtle space-y-2 rounded-xl p-4">
              <div className="text-sm font-medium">Request approval</div>
              <div className="flex flex-wrap gap-2">
                <NativeSelect value={chain} onChange={(e) => setChain(e.target.value)} aria-label="Approval chain">
                  {Object.keys(CHAINS).map((c) => <option key={c}>{c}</option>)}
                </NativeSelect>
                <NativeSelect value={due} onChange={(e) => setDue(Number(e.target.value))} aria-label="Due in">
                  {[[8, "Due in 8 hours"], [24, "Due in 1 day"], [48, "Due in 2 days"], [120, "Due in 5 days"]].map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </NativeSelect>
              </div>
              <Textarea rows={2} placeholder="Note for reviewers (optional)" value={note} onChange={(e) => setNote(e.target.value)} />
              <Button size="sm" disabled={busy} onClick={requestApproval}>{busy ? <Loader2 className="animate-spin" /> : <Send />} Request approval</Button>
            </div>
          )}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base"><MessageSquare className="h-4 w-4" /> Discussion</CardTitle>
          <CardDescription>{comments.length} comment{comments.length === 1 ? "" : "s"}</CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="max-h-[420px] space-y-2 overflow-y-auto">
            {comments.map((c) => (
              <div key={c.id} className="glass-subtle group rounded-xl p-3 text-sm">
                <div className="flex items-center gap-2 text-xs text-muted-foreground">
                  <span className="font-medium text-foreground">{c.user_id}</span> · {formatDate(c.created_at)}
                  {(c.user_id === me?.username || me?.roles.includes("admin")) && (
                    <button className="ml-auto opacity-0 hover:text-destructive group-hover:opacity-100" aria-label="Delete comment"
                      onClick={() => api(`/api/comments/${c.id}`, { method: "DELETE" }).then(load)}>
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
                <p className={cn("mt-1 whitespace-pre-wrap")}>{c.body}</p>
              </div>
            ))}
          </div>
          {can("comments:write") && (
            <div className="flex gap-2">
              <Textarea rows={2} placeholder="Add a comment…" value={body} onChange={(e) => setBody(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) postComment(); }} />
              <Button size="icon" onClick={postComment} disabled={!body.trim()} aria-label="Post comment"><Send /></Button>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
