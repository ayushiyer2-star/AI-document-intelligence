import { expect, test } from "@playwright/test";
import { DOCS, doc, mockApi, trackPageErrors, type Handler } from "./mock-api";

test("lists documents and filters them", async ({ page }) => {
  const errors = trackPageErrors(page);
  const queries: URLSearchParams[] = [];
  await mockApi(page, {
    "GET /api/documents": ((_route, url) => {
      queries.push(url.searchParams);
      return url.searchParams.get("doc_type") === "contract" ? { items: [DOCS[1]], total: 1 } : { items: DOCS, total: 2 };
    }) satisfies Handler,
  });
  await page.goto("/documents");

  const table = page.getByRole("table");
  await expect(table.getByRole("link", { name: /invoice-2041\.pdf/ })).toHaveAttribute("href", "/documents/doc-1");
  await expect(page.getByText("2 documents")).toBeVisible();

  await page.locator("select").first().selectOption("contract");
  await expect(page.getByText("1 documents")).toBeVisible();
  await expect(table.getByRole("link", { name: /invoice-2041\.pdf/ })).toHaveCount(0);
  await expect(table.getByRole("link", { name: /master-services-agreement\.docx/ })).toBeVisible();
  expect(queries.some((q) => q.get("doc_type") === "contract")).toBe(true);
  expect(errors).toEqual([]);
});

test("uploads a file", async ({ page }) => {
  let uploaded = false;
  await mockApi(page, {
    "POST /api/documents/upload": () => {
      uploaded = true;
      return [{ document: doc({ id: "doc-9", filename: "scan.pdf", status: "uploaded", progress: 0 }), duplicate: false }];
    },
  });
  await page.goto("/documents");
  await page.locator('input[type="file"]').setInputFiles({ name: "scan.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4") });
  await expect(page.getByText("1 document(s) uploaded")).toBeVisible();
  expect(uploaded).toBe(true);
});
