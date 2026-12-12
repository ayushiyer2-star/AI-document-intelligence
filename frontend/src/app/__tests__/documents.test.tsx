import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import DocumentsPage from "@/app/documents/page";
import { ToastProvider } from "@/components/toaster";
import { callsTo, mockApi } from "@/test/mock-api";
import { doc } from "@/test/fixtures";

const auth = vi.hoisted(() => ({ permissions: ["documents:write"] as string[] }));
vi.mock("@/lib/auth", () => ({
  useAuth: () => ({ ready: true, me: null, can: (p: string) => auth.permissions.includes(p), logout: () => {} }),
}));

const renderPage = () =>
  render(
    <ToastProvider>
      <DocumentsPage />
    </ToastProvider>,
  );

describe("Documents page", () => {
  beforeEach(() => {
    auth.permissions = ["documents:write"];
  });

  it("lists documents with type, status, risk and a link to the detail page", async () => {
    mockApi({
      "GET /api/documents": {
        items: [
          doc(),
          doc({ id: "doc-2", filename: "msa.docx", doc_type: "contract", status: "failed", risk_level: "high", risk_score: 88, ocr_used: true }),
        ],
        total: 2,
      },
    });
    renderPage();

    const link = await screen.findByRole("link", { name: /invoice-2041\.pdf/ });
    expect(link).toHaveAttribute("href", "/documents/doc-1");
    expect(screen.getByText("2 documents")).toBeInTheDocument();

    const row = screen.getByRole("link", { name: /msa\.docx/ }).closest("tr")!;
    expect(within(row).getByText("Contract")).toBeInTheDocument();
    expect(within(row).getByText("Failed")).toBeInTheDocument();
    expect(within(row).getByText("High")).toBeInTheDocument();
    expect(within(row).getByText("88")).toBeInTheDocument();
    expect(within(row).getByText(/OCR/)).toBeInTheDocument();
  });

  it("shows an empty state when there are no documents", async () => {
    mockApi({ "GET /api/documents": { items: [], total: 0 } });
    renderPage();
    expect(await screen.findByText("No documents found")).toBeInTheDocument();
    expect(screen.getByText("0 documents")).toBeInTheDocument();
  });

  it("shows the API error when loading fails", async () => {
    mockApi({ "GET /api/documents": new Response(JSON.stringify({ detail: "Database unavailable" }), { status: 503 }) });
    renderPage();
    expect(await screen.findByText("Database unavailable")).toBeInTheDocument();
  });

  it("sends filters to the API as query parameters", async () => {
    const fetchMock = mockApi({ "GET /api/documents": { items: [], total: 0 } });
    renderPage();
    await screen.findByText("No documents found");

    await userEvent.selectOptions(screen.getByDisplayValue("All types"), "contract");
    await userEvent.selectOptions(screen.getByDisplayValue("All risk levels"), "critical");

    await waitFor(() => {
      const url = new URL(String(callsTo(fetchMock, "/api/documents").at(-1)![0]));
      expect(url.searchParams.get("doc_type")).toBe("contract");
      expect(url.searchParams.get("risk_level")).toBe("critical");
      expect(url.searchParams.get("limit")).toBe("100");
      expect(url.searchParams.has("status")).toBe(false);
    });
  });

  it("uploads picked files and confirms with a toast", async () => {
    const fetchMock = mockApi({
      "GET /api/documents": { items: [], total: 0 },
      "POST /api/documents/upload": [
        { document: doc({ id: "new-1", filename: "a.pdf" }), duplicate: false },
        { document: doc({ id: "new-2", filename: "b.pdf" }), duplicate: true },
      ],
    });
    const { container } = renderPage();
    await screen.findByText("No documents found");

    const input = container.querySelector<HTMLInputElement>('input[type="file"]')!;
    await userEvent.upload(input, [new File(["%PDF"], "a.pdf", { type: "application/pdf" }), new File(["%PDF"], "b.pdf", { type: "application/pdf" })]);

    expect(await screen.findByText("1 document(s) uploaded")).toBeInTheDocument();
    expect(screen.getByText(/1 duplicate\(s\) skipped/)).toBeInTheDocument();
    const [, init] = callsTo(fetchMock, "/api/documents/upload", "POST")[0];
    const form = (init as RequestInit).body as FormData;
    expect(form.getAll("files").map((f) => (f as File).name)).toEqual(["a.pdf", "b.pdf"]);
  });

  it("shows an error toast when the upload fails", async () => {
    mockApi({
      "GET /api/documents": { items: [], total: 0 },
      "POST /api/documents/upload": new Response(JSON.stringify({ detail: "File too large" }), { status: 413 }),
    });
    const { container } = renderPage();
    await screen.findByText("No documents found");
    await userEvent.upload(container.querySelector<HTMLInputElement>('input[type="file"]')!, new File(["x"], "big.pdf"));
    expect(await screen.findByText("Upload failed")).toBeInTheDocument();
    expect(screen.getByText("File too large")).toBeInTheDocument();
  });

  it("ingests a document from a URL", async () => {
    const fetchMock = mockApi({
      "GET /api/documents": { items: [], total: 0 },
      "POST /api/documents/ingest-url": { document: doc({ filename: "report.pdf" }), duplicate: false },
    });
    renderPage();
    await screen.findByText("No documents found");

    const button = screen.getByRole("button", { name: "Fetch & ingest" });
    expect(button).toBeDisabled();
    await userEvent.type(screen.getByPlaceholderText("https://example.com/report.pdf"), "https://example.com/report.pdf");
    await userEvent.click(button);

    expect(await screen.findByText("Ingesting report.pdf")).toBeInTheDocument();
    const [, init] = callsTo(fetchMock, "/api/documents/ingest-url", "POST")[0];
    expect(JSON.parse(String((init as RequestInit).body))).toEqual({ url: "https://example.com/report.pdf" });
  });

  it("hides upload controls without the documents:write permission", async () => {
    auth.permissions = [];
    mockApi({ "GET /api/documents": { items: [], total: 0 } });
    renderPage();
    await screen.findByText("No documents found");
    expect(screen.queryByText("Drop files here or click to browse")).not.toBeInTheDocument();
    expect(screen.queryByText("Ingest from URL")).not.toBeInTheDocument();
  });
});
