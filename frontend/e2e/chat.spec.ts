import { expect, test } from "@playwright/test";
import { cors, mockApi, sse, trackPageErrors, type Handler } from "./mock-api";

test("asks a question and streams a cited answer", async ({ page }) => {
  const errors = trackPageErrors(page);
  const source = { index: 1, document_id: "doc-1", filename: "invoice-2041.pdf", page: 1, score: 0.9, text: "Total due: $4,200 by March 1." };
  let conversations: unknown[] = [];
  let request: { message?: string; document_ids?: string[] } = {};
  await mockApi(page, {
    "GET /api/chat/conversations": () => conversations,
    "POST /api/chat/stream": (async (route) => {
      request = route.request().postDataJSON();
      conversations = [{ id: "c1", title: "How much is due?", document_ids: ["doc-1"], created_at: "2026-01-15T10:00:00Z" }];
      await route.fulfill({
        headers: { ...cors, "content-type": "text/event-stream" },
        body: sse([
          { type: "conversation", conversation_id: "c1" },
          { type: "sources", sources: [source] },
          { type: "token", content: "The total due is **$4,200** [1]." },
          { type: "done", answer: "The total due is **$4,200** [1].", sources: [source] },
        ]),
      });
    }) satisfies Handler,
  });
  await page.goto("/chat");

  await page.getByLabel(/invoice-2041\.pdf/).check();
  await expect(page.getByText("Scope (1 selected)")).toBeVisible();

  const box = page.getByPlaceholder(/Ask a question/);
  await box.fill("How much is due?");
  await box.press("Enter");

  await expect(page.getByText("$4,200", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "[1]" })).toBeVisible();
  await expect(page.getByRole("button", { name: "How much is due?" })).toBeVisible(); // sidebar refreshed
  expect(request).toMatchObject({ message: "How much is due?", document_ids: ["doc-1"] });
  expect(errors).toEqual([]);
});
