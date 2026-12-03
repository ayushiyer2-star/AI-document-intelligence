"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ClipboardCheck, ExternalLink } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { EmptyState, PageHeader } from "@/components/page-header";
import { ApprovalCard } from "@/components/review-panel";
import { api, type Approval } from "@/lib/api";

const SCOPES = [
  ["inbox", "Waiting for me"],
  ["mine", "My requests"],
  ["all", "All"],
] as const;

export default function ApprovalsPage() {
  const [scope, setScope] = useState<string>("inbox");
  const [rows, setRows] = useState<Approval[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api<Approval[]>(`/api/approvals?scope=${scope}`).then(setRows).catch((e) => setError(e.message));
  }, [scope]);
  useEffect(load, [load]);

  const overdue = rows.filter((r) => r.overdue).length;
  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader eyebrow="Intelligence" title="Approvals"
        description="Multi-step reviews with due dates. Request one from a document's Review tab, or let a workflow rule request it automatically." />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Tabs value={scope} onValueChange={setScope}>
          <TabsList>{SCOPES.map(([v, l]) => <TabsTrigger key={v} value={v}>{l}</TabsTrigger>)}</TabsList>
        </Tabs>
        {overdue > 0 && <span className="text-sm text-muted-foreground">{overdue} overdue</span>}
      </div>
      {error && <p className="mb-3 text-sm text-destructive">{error}</p>}
      {rows.length === 0 ? (
        <Card><EmptyState icon={ClipboardCheck} title={scope === "inbox" ? "Nothing waiting for you" : "No approvals yet"}
          description={scope === "inbox" ? "Approvals that need your role's decision show up here." : "Requests appear here once created."} /></Card>
      ) : (
        <div className="space-y-3">
          {rows.map((a) => (
            <Card key={a.id}>
              <CardContent className="space-y-2 p-4">
                <Link href={`/documents/${a.document_id}`} className="inline-flex items-center gap-1.5 text-xs text-primary hover:underline">
                  <ExternalLink className="h-3 w-3" /> Open document
                </Link>
                <ApprovalCard a={a} onChange={load} showDoc />
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
