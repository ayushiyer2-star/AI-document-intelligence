import { describe, expect, it, vi } from "vitest";
import { API_URL, ApiError, api, setTokenProvider, streamChat, type ChatEvent } from "@/lib/api";
import { API, mockApi, sse } from "@/test/mock-api";

describe("api()", () => {
  it("uses the configured API URL", () => {
    expect(API_URL).toBe(API);
  });

  it("returns parsed JSON and sends JSON bodies with a content type", async () => {
    const fetchMock = mockApi({ "POST /api/search": { results: [] } });
    await expect(api("/api/search", { method: "POST", body: JSON.stringify({ query: "x" }) })).resolves.toEqual({ results: [] });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe(`${API}/api/search`);
    expect((init as RequestInit).headers).toMatchObject({ "Content-Type": "application/json" });
  });

  it("does not set a content type for FormData uploads", async () => {
    const fetchMock = mockApi({ "POST /api/documents/upload": [] });
    await api("/api/documents/upload", { method: "POST", body: new FormData() });
    expect((fetchMock.mock.calls[0][1] as RequestInit).headers).not.toHaveProperty("Content-Type");
  });

  it("adds a bearer token when a token provider is set", async () => {
    const fetchMock = mockApi({ "GET /api/me": {} });
    setTokenProvider(async () => "tok-123");
    try {
      await api("/api/me");
    } finally {
      setTokenProvider(async () => undefined);
    }
    expect((fetchMock.mock.calls[0][1] as RequestInit).headers).toMatchObject({ Authorization: "Bearer tok-123" });
  });

  it("throws ApiError with the server's detail message", async () => {
    mockApi({ "GET /api/documents": new Response(JSON.stringify({ detail: "Forbidden for viewer" }), { status: 403 }) });
    const err = await api<never>("/api/documents").catch((e: ApiError) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(403);
    expect(err.message).toBe("Forbidden for viewer");
  });

  it("serializes structured validation details", async () => {
    mockApi({ "POST /api/search": new Response(JSON.stringify({ detail: [{ msg: "field required" }] }), { status: 422 }) });
    await expect(api("/api/search", { method: "POST", body: "{}" })).rejects.toThrow('[{"msg":"field required"}]');
  });

  it("returns undefined for 204 responses", async () => {
    mockApi({ "DELETE /api/chat/conversations/c1": new Response(null, { status: 204 }) });
    await expect(api("/api/chat/conversations/c1", { method: "DELETE" })).resolves.toBeUndefined();
  });
});

describe("streamChat()", () => {
  it("parses server-sent events in order", async () => {
    const events: ChatEvent[] = [
      { type: "conversation", conversation_id: "c1" },
      { type: "token", content: "Hello" },
      { type: "token", content: " world" },
      { type: "done", answer: "Hello world", sources: [] },
    ];
    const fetchMock = mockApi({ "POST /api/chat/stream": () => sse(events) });
    const onEvent = vi.fn();
    await streamChat({ message: "hi", document_ids: ["d1"] }, onEvent);
    expect(onEvent.mock.calls.map((c) => c[0])).toEqual(events);
    expect(JSON.parse(String((fetchMock.mock.calls[0][1] as RequestInit).body))).toEqual({ message: "hi", document_ids: ["d1"] });
  });

  it("handles events split across network chunks", async () => {
    const text = 'data: {"type":"token","content":"ab"}\n\ndata: {"type":"to' + 'ken","content":"cd"}\n\n';
    const chunks = [text.slice(0, 20), text.slice(20, 45), text.slice(45)];
    const body = new ReadableStream({
      start(c) {
        chunks.forEach((s) => c.enqueue(new TextEncoder().encode(s)));
        c.close();
      },
    });
    mockApi({ "POST /api/chat/stream": () => new Response(body) });
    const onEvent = vi.fn();
    await streamChat({ message: "hi", document_ids: [] }, onEvent);
    expect(onEvent.mock.calls.map((c) => c[0].content)).toEqual(["ab", "cd"]);
  });

  it("throws on an error status", async () => {
    mockApi({ "POST /api/chat/stream": new Response("LLM not configured", { status: 503 }) });
    await expect(streamChat({ message: "hi", document_ids: [] }, vi.fn())).rejects.toThrow("LLM not configured");
  });
});
