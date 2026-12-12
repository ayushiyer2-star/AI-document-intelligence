import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";
import SearchPage from "@/app/search/page";
import { callsTo, mockApi } from "@/test/mock-api";

const hit = {
  document_id: "doc-7",
  filename: "msa.pdf",
  page: 4,
  score: 0.83127,
  text: "Either party may terminate with 30 days notice.",
  highlights: ["Either party may <em>terminate</em> with 30 days <em>notice</em>."],
};

describe("Search page", () => {
  afterEach(() => window.history.replaceState(null, "", "/"));

  it("searches and renders results with highlighted matches", async () => {
    const fetchMock = mockApi({ "POST /api/search": { results: [hit] } });
    render(<SearchPage />);

    await userEvent.type(screen.getByRole("textbox"), "termination notice");
    await userEvent.click(screen.getByRole("button", { name: /search/i }));

    const link = await screen.findByRole("link", { name: /msa\.pdf/ });
    expect(link).toHaveAttribute("href", "/documents/doc-7");
    expect(screen.getByText("· page 4")).toBeInTheDocument();
    expect(screen.getByText("score 0.8313")).toBeInTheDocument();
    const marks = document.querySelectorAll("mark");
    expect(Array.from(marks).map((m) => m.textContent)).toEqual(["terminate", "notice"]);

    const [, init] = callsTo(fetchMock, "/api/search", "POST")[0];
    expect(JSON.parse(String((init as RequestInit).body))).toEqual({ query: "termination notice", top_k: 20 });
  });

  it("never renders HTML from highlights other than <em>", async () => {
    mockApi({ "POST /api/search": { results: [{ ...hit, highlights: ['<img src=x onerror="alert(1)"> <em>hit</em>'] }] } });
    render(<SearchPage />);
    await userEvent.type(screen.getByRole("textbox"), "hit{Enter}");
    await screen.findByRole("link", { name: /msa\.pdf/ });
    expect(document.querySelector("img")).toBeNull();
    expect(screen.getByText(/<img src=x/)).toBeInTheDocument();
  });

  it("falls back to the passage text when there are no highlights", async () => {
    mockApi({ "POST /api/search": { results: [{ ...hit, highlights: [] }] } });
    render(<SearchPage />);
    await userEvent.type(screen.getByRole("textbox"), "notice{Enter}");
    expect(await screen.findByText("Either party may terminate with 30 days notice.…")).toBeInTheDocument();
  });

  it("shows a no-results message", async () => {
    mockApi({ "POST /api/search": { results: [] } });
    render(<SearchPage />);
    await userEvent.type(screen.getByRole("textbox"), "nothing{Enter}");
    expect(await screen.findByText("No results.")).toBeInTheDocument();
  });

  it("does not call the API for a blank query", async () => {
    const fetchMock = mockApi({});
    render(<SearchPage />);
    await userEvent.type(screen.getByRole("textbox"), "   {Enter}");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("shows the API error", async () => {
    mockApi({ "POST /api/search": new Response(JSON.stringify({ detail: "Search backend offline" }), { status: 502 }) });
    render(<SearchPage />);
    await userEvent.type(screen.getByRole("textbox"), "x{Enter}");
    expect(await screen.findByText("Search backend offline")).toBeInTheDocument();
  });

  it("runs the query from a ?q= deep link", async () => {
    window.history.replaceState(null, "", "/search?q=invoice%20INV-2041");
    const fetchMock = mockApi({ "POST /api/search": { results: [hit] } });
    render(<SearchPage />);
    expect(await screen.findByRole("link", { name: /msa\.pdf/ })).toBeInTheDocument();
    expect(screen.getByRole("textbox")).toHaveValue("invoice INV-2041");
    expect(JSON.parse(String((callsTo(fetchMock, "/api/search", "POST")[0][1] as RequestInit).body)).query).toBe("invoice INV-2041");
  });
});
