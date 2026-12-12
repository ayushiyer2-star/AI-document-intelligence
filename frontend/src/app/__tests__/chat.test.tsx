import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import ChatPage from "@/app/chat/page";
import { callsTo, mockApi, sse } from "@/test/mock-api";
import { doc } from "@/test/fixtures";

const source = { index: 1, document_id: "doc-1", filename: "invoice-2041.pdf", page: 2, score: 0.9, text: "Payment due within 30 days." };

const baseRoutes = {
  "GET /api/documents": { items: [doc(), doc({ id: "doc-2", filename: "msa.docx", doc_type: "contract" })], total: 2 },
  "GET /api/chat/conversations": [{ id: "conv-1", title: "Payment terms", document_ids: ["doc-2"], created_at: "2026-01-01T00:00:00Z" }],
};

describe("Chat page", () => {
  it("loads processed documents and past conversations", async () => {
    const fetchMock = mockApi(baseRoutes);
    render(<ChatPage />);

    expect(await screen.findByText("invoice-2041.pdf")).toBeInTheDocument();
    expect(screen.getByText("msa.docx")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Payment terms" })).toBeInTheDocument();
    expect(screen.getByText("Scope (all documents)")).toBeInTheDocument();

    const url = new URL(String(callsTo(fetchMock, "/api/documents")[0][0]));
    expect(url.searchParams.get("status")).toBe("completed");
  });

  it("filters the document list and scopes the chat to selected documents", async () => {
    mockApi(baseRoutes);
    render(<ChatPage />);
    await screen.findByText("msa.docx");

    await userEvent.type(screen.getByPlaceholderText("Filter…"), "MSA");
    expect(screen.queryByText("invoice-2041.pdf")).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("checkbox"));
    expect(screen.getByText("Scope (1 selected)")).toBeInTheDocument();
    expect(screen.getByText(/1 selected document\(s\)/)).toBeInTheDocument();
  });

  it("streams an answer with citations into the conversation", async () => {
    const fetchMock = mockApi({
      ...baseRoutes,
      "POST /api/chat/stream": () =>
        sse([
          { type: "conversation", conversation_id: "conv-new" },
          { type: "sources", sources: [source] },
          { type: "token", content: "Payment is due " },
          { type: "token", content: "in 30 days [1]." },
          { type: "done", answer: "Payment is due in 30 days [1].", sources: [source] },
        ]),
    });
    render(<ChatPage />);
    await screen.findByText("invoice-2041.pdf");
    await userEvent.click(screen.getByRole("checkbox", { name: /invoice-2041\.pdf/ }));

    await userEvent.type(screen.getByPlaceholderText(/Ask a question/), "When is payment due?{Enter}");

    expect(await screen.findByText(/Payment is due in 30 days/)).toBeInTheDocument();
    expect(screen.getByText("When is payment due?")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "[1]" })).toHaveAttribute("title", "Show this passage in the document");
    expect(screen.getByText("1 sources")).toBeInTheDocument();

    const [, init] = callsTo(fetchMock, "/api/chat/stream", "POST")[0];
    expect(JSON.parse(String((init as RequestInit).body))).toEqual({
      message: "When is payment due?",
      conversation_id: null,
      document_ids: ["doc-1"],
    });
    // The new conversation makes the sidebar refresh
    await waitFor(() => expect(callsTo(fetchMock, "/api/chat/conversations").length).toBeGreaterThan(1));
  });

  it("sends a suggested question with one click", async () => {
    const fetchMock = mockApi({ ...baseRoutes, "POST /api/chat/stream": () => sse([{ type: "done", answer: "Two parties.", sources: [] }]) });
    render(<ChatPage />);
    await userEvent.click(await screen.findByRole("button", { name: "List all parties and their obligations" }));
    expect(await screen.findByText("Two parties.")).toBeInTheDocument();
    expect(JSON.parse(String((callsTo(fetchMock, "/api/chat/stream", "POST")[0][1] as RequestInit).body)).message).toBe(
      "List all parties and their obligations",
    );
  });

  it("shows a failed request in the conversation", async () => {
    mockApi({ ...baseRoutes, "POST /api/chat/stream": new Response("LLM not configured", { status: 503 }) });
    render(<ChatPage />);
    await userEvent.type(await screen.findByPlaceholderText(/Ask a question/), "hello{Enter}");
    expect(await screen.findByText("Request failed: LLM not configured")).toBeInTheDocument();
  });

  it("opens a past conversation and restores its messages and scope", async () => {
    mockApi({
      ...baseRoutes,
      "GET /api/chat/conversations/conv-1": {
        messages: [
          { role: "user", content: "What are the payment terms?", sources: null },
          { role: "assistant", content: "Net 30.", sources: [] },
        ],
      },
    });
    render(<ChatPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Payment terms" }));

    expect(await screen.findByText("What are the payment terms?")).toBeInTheDocument();
    expect(screen.getByText("Net 30.")).toBeInTheDocument();
    expect(screen.getByText("Scope (1 selected)")).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: /msa\.docx/ })).toBeChecked();
  });

  it("deletes a conversation", async () => {
    let conversations = baseRoutes["GET /api/chat/conversations"];
    const fetchMock = mockApi({
      ...baseRoutes,
      "GET /api/chat/conversations": () => conversations,
      "DELETE /api/chat/conversations/conv-1": () => {
        conversations = [];
        return new Response(null, { status: 204 });
      },
    });
    render(<ChatPage />);
    const item = (await screen.findByRole("button", { name: "Payment terms" })).parentElement!;
    await userEvent.click(within(item).getByRole("button", { name: "Delete conversation" }));

    expect(await screen.findByText("No conversations yet.")).toBeInTheDocument();
    expect(callsTo(fetchMock, "/api/chat/conversations/conv-1", "DELETE")).toHaveLength(1);
  });
});
