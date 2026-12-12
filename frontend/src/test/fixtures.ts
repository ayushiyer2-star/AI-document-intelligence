import type { DocumentSummary } from "@/lib/api";

export function doc(overrides: Partial<DocumentSummary> = {}): DocumentSummary {
  return {
    id: "doc-1",
    filename: "invoice-2041.pdf",
    content_type: "application/pdf",
    size_bytes: 2048,
    source: "upload",
    uploaded_by: "alice",
    status: "completed",
    progress: 100,
    error: null,
    page_count: 3,
    ocr_used: false,
    ocr_confidence: null,
    doc_type: "invoice",
    risk_score: 42,
    risk_level: "medium",
    review_status: "none",
    tags: [],
    created_at: "2026-01-15T10:00:00Z",
    updated_at: "2026-01-15T10:00:00Z",
    ...overrides,
  };
}
