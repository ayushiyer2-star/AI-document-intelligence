export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

let tokenProvider: () => Promise<string | undefined> = async () => undefined;
export function setTokenProvider(fn: () => Promise<string | undefined>) {
  tokenProvider = fn;
}

async function authHeaders(): Promise<Record<string, string>> {
  const token = await tokenProvider();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { ...(await authHeaders()), ...(init.headers as Record<string, string>) };
  if (init.body && !(init.body instanceof FormData)) headers["Content-Type"] = "application/json";
  const res = await fetch(`${API_URL}${path}`, { ...init, headers });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {}
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export async function fileUrl(documentId: string): Promise<string> {
  const res = await fetch(`${API_URL}/api/documents/${documentId}/file`, { headers: await authHeaders() });
  if (!res.ok) throw new ApiError(res.status, "Download failed");
  return URL.createObjectURL(await res.blob());
}

export type ChatEvent =
  | { type: "conversation"; conversation_id: string }
  | { type: "sources"; sources: Source[] }
  | { type: "token"; content: string }
  | { type: "done"; answer: string; sources: Source[] }
  | { type: "error"; message: string };

export async function streamChat(
  body: { message: string; conversation_id?: string | null; document_ids: string[] },
  onEvent: (e: ChatEvent) => void,
  signal?: AbortSignal,
) {
  const res = await fetch(`${API_URL}/api/chat/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(await authHeaders()) },
    body: JSON.stringify(body),
    signal,
  });
  if (!res.ok || !res.body) throw new ApiError(res.status, await res.text());
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split("\n\n");
    buffer = parts.pop() ?? "";
    for (const part of parts) {
      const line = part.trim();
      if (line.startsWith("data:")) onEvent(JSON.parse(line.slice(5).trim()) as ChatEvent);
    }
  }
}

// ----------------------------------------------------------------------------- types
export type DocStatus =
  | "uploaded" | "scanning" | "parsing" | "ocr" | "indexing" | "analyzing" | "completed" | "failed" | "quarantined";

export interface DocumentSummary {
  id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  source: string;
  uploaded_by: string;
  visibility?: "org" | "private";
  status: DocStatus;
  progress: number;
  error: string | null;
  page_count: number;
  ocr_used: boolean;
  ocr_confidence: number | null;
  doc_type: string | null;
  risk_score: number | null;
  risk_level: string | null;
  review_status: string;
  tags: string[];
  created_at: string;
  updated_at: string;
}

export interface RiskFinding {
  source: "rule" | "llm" | "presidio";
  category: string;
  title: string;
  severity: "low" | "medium" | "high" | "critical";
  description: string;
  evidence: string;
  recommendation: string;
  regulation?: string | null;
}

export interface PiiGroup {
  entity_type: string;
  count: number;
  max_score: number;
  samples: string[];
}

export interface TableData {
  page: number | null;
  markdown: string;
  columns: string[];
  rows: Record<string, string>[];
}

export interface DocumentDetail extends DocumentSummary {
  classification: { doc_type?: string; confidence?: number; language?: string; title?: string; tags?: string[] } | null;
  summary: {
    executive_summary?: string;
    key_points?: string[];
    entities?: Record<string, string[]>;
    action_items?: string[];
    sentiment?: string;
  } | null;
  extracted: {
    schema?: string;
    data?: Record<string, unknown>;
    custom?: Record<string, unknown>;
    corrected_fields?: string[];
    corrected_by?: string;
  } | null;
  risks: RiskFinding[] | null;
  pii: PiiGroup[] | null;
  tables: TableData[] | null;
  file_metadata: Record<string, unknown> | null;
  pages: { page: number; text: string; ocr: boolean; confidence: number | null }[] | null;
}

export interface Source {
  index: number;
  document_id: string;
  filename: string;
  page: number | null;
  score: number;
  text: string;
}

export interface Stats {
  total: number;
  pages: number;
  ocr_documents: number;
  needs_review: number;
  by_status: Record<string, number>;
  by_type: Record<string, number>;
  by_risk: Record<string, number>;
}

export interface Condition {
  field: string;
  op: string;
  value: unknown;
}
export interface Action {
  type: string;
  params: Record<string, unknown>;
}
export interface WorkflowRule {
  id: string;
  name: string;
  description: string;
  enabled: boolean;
  trigger: string;
  conditions: Condition[];
  match: "all" | "any";
  actions: Action[];
  created_by: string;
  created_at: string;
}
export interface WorkflowRun {
  id: string;
  rule_id: string | null;
  rule_name: string;
  document_id: string | null;
  status: string;
  results: Record<string, unknown>[];
  created_at: string;
}

export interface EvalRun {
  id: string;
  status: string;
  document_ids: string[];
  metrics: Record<string, number | string> | null;
  samples: { question: string; reference?: string; answer?: string; scores?: Record<string, number | null> }[] | null;
  error: string | null;
  created_at: string;
}

export interface Me {
  id: string;
  username: string;
  email: string | null;
  roles: string[];
  permissions: string[];
}

// ----------------------------------------------------------------------------- files & downloads
async function authFetch(path: string, init: RequestInit = {}) {
  const res = await fetch(`${API_URL}${path}`, { ...init, headers: { ...(await authHeaders()), ...(init.headers as Record<string, string>) } });
  if (!res.ok) throw new ApiError(res.status, res.statusText);
  return res;
}

export async function fileBuffer(documentId: string): Promise<ArrayBuffer> {
  return (await authFetch(`/api/documents/${documentId}/file`)).arrayBuffer();
}

/** Download an authenticated API resource as a file (CSV/JSON exports). */
export async function download(path: string, filename: string) {
  const blob = await (await authFetch(path)).blob();
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

export async function uploadForm<T>(path: string, form: FormData): Promise<T> {
  return api<T>(path, { method: "POST", body: form });
}

// ----------------------------------------------------------------------------- review & collaboration
export interface ApprovalStep {
  role: string;
  status: "pending" | "waiting" | "approved" | "rejected" | "skipped";
  decided_by: string | null;
  decided_at: string | null;
  comment: string;
}
export interface Approval {
  id: string;
  document_id: string;
  title: string;
  note: string;
  steps: ApprovalStep[];
  current_step: number;
  status: "pending" | "approved" | "rejected" | "cancelled";
  requested_by: string;
  due_at: string | null;
  created_at: string;
  completed_at: string | null;
  filename: string | null;
  overdue: boolean;
  can_decide: boolean;
}
export interface CommentItem {
  id: string;
  document_id: string;
  user_id: string;
  body: string;
  created_at: string;
}
export interface FieldSpec {
  name: string;
  description: string;
  type: "string" | "number" | "date" | "boolean" | "list";
}
export interface DocType {
  id: string;
  key: string;
  name: string;
  description: string;
  keywords: string[];
  fields: FieldSpec[];
  enabled: boolean;
  created_by: string;
  created_at: string;
}

// ----------------------------------------------------------------------------- integrations
export interface ApiKeyItem {
  id: string;
  name: string;
  prefix: string;
  roles: string[];
  created_by: string;
  created_at: string;
  last_used_at: string | null;
  revoked: boolean;
}
export interface ConnectorItem {
  id: string;
  name: string;
  kind: "s3" | "imap" | "folder" | "gdrive" | "m365";
  config: Record<string, string>;
  enabled: boolean;
  last_run_at: string | null;
  last_status: "never" | "ok" | "error";
  last_error: string | null;
  items_ingested: number;
  created_at: string;
}
export interface IntegrationSettings {
  values: Record<string, { configured: boolean; preview: string }>;
  public_base_url: string;
  slack_command_url: string;
  poll_seconds: number;
}

// ----------------------------------------------------------------------------- analytics
export interface AnalyticsOverview {
  range_days: number;
  kpis: {
    documents: number;
    documents_in_range: number;
    pages: number;
    avg_processing_seconds: number | null;
    straight_through_pct: number | null;
    high_risk: number;
    pending_approvals: number;
    overdue_approvals: number;
    ocr_documents: number;
  };
  spend_by_currency: { currency: string; amount: number }[];
  timeseries: { date: string; uploaded: number; completed: number }[];
  risk_by_week: { week: string; low: number; medium: number; high: number; critical: number }[];
  spend_by_vendor: { vendor: string; currency: string; amount: number; documents: number }[];
  processing_by_type: { doc_type: string; avg_seconds: number; documents: number }[];
  risk_categories: { category: string; count: number }[];
  doc_types: { doc_type: string; count: number }[];
}
export interface GraphNode {
  id: string;
  label: string;
  kind: "document" | "organization" | "person";
  doc_type?: string | null;
  risk_level?: string | null;
  document_id?: string;
  degree?: number;
  aliases?: string[];
}
export interface GraphData {
  nodes: GraphNode[];
  links: { source: string; target: string; relation: string }[];
  stats: { documents: number; entities: number; shared_entities: number };
}
