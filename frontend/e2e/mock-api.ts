import type { Page, Route } from "@playwright/test";

/** The build's NEXT_PUBLIC_API_URL; the default matches src/lib/api.ts. */
export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Handler = (route: Route, url: URL) => unknown | Promise<unknown>;

export const doc = (o: Record<string, unknown> = {}) => ({
  id: "doc-1",
  filename: "invoice-2041.pdf",
  content_type: "application/pdf",
  size_bytes: 20480,
  source: "upload",
  uploaded_by: "alice",
  status: "completed",
  progress: 100,
  error: null,
  page_count: 2,
  ocr_used: false,
  ocr_confidence: null,
  doc_type: "invoice",
  risk_score: 35,
  risk_level: "medium",
  review_status: "none",
  tags: [],
  created_at: "2026-01-15T10:00:00Z",
  updated_at: "2026-01-15T10:00:00Z",
  ...o,
});

export const DOCS = [doc(), doc({ id: "doc-2", filename: "master-services-agreement.docx", doc_type: "contract", risk_level: "high", risk_score: 81 })];

const DEFAULTS: Record<string, Handler | unknown> = {
  "GET /api/health": {
    status: "ok",
    checks: { postgres: true, qdrant: true, elasticsearch: true, redis: true, llm: { ok: true, provider: "anthropic", configured: "claude" } },
  },
  "GET /api/me": {
    id: "u1",
    username: "alice",
    email: null,
    roles: ["admin"],
    permissions: ["documents:write", "integrations:manage", "eval:run", "audit:read"],
  },
  "GET /api/documents": { items: DOCS, total: DOCS.length },
  "GET /api/documents/stats": {
    total: 2,
    pages: 4,
    ocr_documents: 0,
    needs_review: 0,
    by_status: { completed: 2 },
    by_type: { invoice: 1, contract: 1 },
    by_risk: { medium: 1, high: 1 },
  },
  "GET /api/chat/conversations": [],
};

/**
 * Answer every request to the API with mocks. `overrides` replace or add routes keyed by "METHOD /path".
 * Unmatched calls get a 404 and are recorded in the returned list, so a test can assert none happened.
 */
export async function mockApi(page: Page, overrides: Record<string, Handler | unknown> = {}) {
  const routes = { ...DEFAULTS, ...overrides };
  const unmatched: string[] = [];
  await page.route(`${API_URL}/**`, async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const key = `${req.method()} ${url.pathname}`;
    if (req.method() === "OPTIONS") return route.fulfill({ status: 204, headers: cors });
    if (!(key in routes)) {
      unmatched.push(key);
      return route.fulfill({ status: 404, headers: cors, json: { detail: `Not mocked: ${key}` } });
    }
    const handler = routes[key];
    const out = typeof handler === "function" ? await (handler as Handler)(route, url) : handler;
    if (out === undefined) return; // handler fulfilled the route itself
    return route.fulfill({ headers: cors, json: out });
  });
  return { unmatched };
}

export const cors = {
  "access-control-allow-origin": "*",
  "access-control-allow-headers": "*",
  "access-control-allow-methods": "*",
};

/** Body of a server-sent-events response, as /api/chat/stream sends it. */
export const sse = (events: unknown[]) => events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join("");

/** Fail the test on uncaught page errors (React crashes, bad hydration, etc.). */
export function trackPageErrors(page: Page) {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  return errors;
}
