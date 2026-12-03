"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { RefreshCw, ScrollText } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input, NativeSelect } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { EmptyState, PageHeader } from "@/components/page-header";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/utils";

interface AuditEntry {
  id: string;
  user: string;
  action: string;
  resource: string;
  details: Record<string, unknown> | null;
  created_at: string;
}

export default function AuditPage() {
  const [rows, setRows] = useState<AuditEntry[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [action, setAction] = useState("");

  const load = () => api<AuditEntry[]>("/api/audit?limit=500").then(setRows).catch((e) => setError(e.message));
  useEffect(() => {
    load();
  }, []);

  const actions = useMemo(() => Array.from(new Set(rows.map((r) => r.action))).sort(), [rows]);
  const visible = rows.filter(
    (r) => (!action || r.action === action) && (!q || `${r.user} ${r.resource} ${JSON.stringify(r.details)}`.toLowerCase().includes(q.toLowerCase())),
  );

  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader eyebrow="Governance" title="Audit log" description="Immutable record of uploads, downloads, reviews, extractions, workflow changes and evaluations.">
        <Button variant="secondary" onClick={load}><RefreshCw /> Refresh</Button>
      </PageHeader>
      {error && <p className="mb-4 text-sm text-destructive">{error}</p>}
      <div className="mb-3 flex flex-wrap gap-2">
        <Input className="w-72" placeholder="Search user, resource, details…" value={q} onChange={(e) => setQ(e.target.value)} />
        <NativeSelect value={action} onChange={(e) => setAction(e.target.value)}>
          <option value="">All actions</option>
          {actions.map((a) => <option key={a}>{a}</option>)}
        </NativeSelect>
        <span className="ml-auto self-center text-sm text-muted-foreground">{visible.length} events</span>
      </div>
      <Card>
        {visible.length === 0 ? (
          <EmptyState icon={ScrollText} title="No audit events" description="Actions taken in DocIntel are recorded here." />
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>When</TableHead>
                <TableHead>User</TableHead>
                <TableHead>Action</TableHead>
                <TableHead>Resource</TableHead>
                <TableHead className="hidden lg:table-cell">Details</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {visible.map((r) => (
                <TableRow key={r.id}>
                  <TableCell className="whitespace-nowrap text-xs text-muted-foreground">{formatDate(r.created_at)}</TableCell>
                  <TableCell className="font-medium">{r.user}</TableCell>
                  <TableCell><Badge variant="glass" className="font-mono">{r.action}</Badge></TableCell>
                  <TableCell className="font-mono text-xs">
                    {r.action.startsWith("document.") && r.action !== "document.delete" ? (
                      <Link href={`/documents/${r.resource}`} className="text-primary hover:underline">{r.resource.slice(0, 8)}</Link>
                    ) : (
                      r.resource.slice(0, 8) || "—"
                    )}
                  </TableCell>
                  <TableCell className="hidden max-w-md truncate font-mono text-xs text-muted-foreground lg:table-cell">{r.details ? JSON.stringify(r.details) : "—"}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Card>
    </div>
  );
}
