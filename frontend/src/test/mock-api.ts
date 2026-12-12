import { vi } from "vitest";

export const API = "http://api.test";

type Handler = (req: { url: URL; init: RequestInit; body: unknown }) => unknown | Response | Promise<unknown | Response>;

/**
 * Stub global fetch with a small router keyed by "METHOD /path".
 * Handlers return a plain value (sent as JSON 200) or a Response.
 * Unmatched requests fail the test loudly with a 500 that names the route.
 */
export function mockApi(routes: Record<string, Handler | unknown>) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = new URL(typeof input === "string" ? input : input.toString());
    const method = (init.method ?? "GET").toUpperCase();
    const key = `${method} ${url.pathname}`;
    if (!(key in routes)) return new Response(JSON.stringify({ detail: `unmocked ${key}` }), { status: 500 });
    const route = routes[key];
    let body: unknown = init.body;
    if (typeof body === "string") {
      try {
        body = JSON.parse(body);
      } catch {}
    }
    const out = typeof route === "function" ? await (route as Handler)({ url, init, body }) : route;
    return out instanceof Response ? out : new Response(JSON.stringify(out), { status: 200, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

/** Build a server-sent-events Response from a list of events, as /api/chat/stream sends them. */
export function sse(events: unknown[]) {
  const text = events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join("");
  return new Response(text, { headers: { "Content-Type": "text/event-stream" } });
}

/** Find the fetch calls made to a path (optionally with a method). */
export function callsTo(fetchMock: ReturnType<typeof mockApi>, path: string, method = "GET") {
  return fetchMock.mock.calls.filter(([input, init]) => {
    const url = new URL(String(input));
    return url.pathname === path && ((init as RequestInit | undefined)?.method ?? "GET").toUpperCase() === method;
  });
}
