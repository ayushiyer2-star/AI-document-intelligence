import { expect, test } from "@playwright/test";
import { mockApi, type Handler } from "./mock-api";

test("searches and opens a result", async ({ page }) => {
  let body: { query?: string } = {};
  await mockApi(page, {
    "POST /api/search": ((route) => {
      body = route.request().postDataJSON();
      return {
        results: [
          {
            document_id: "doc-2",
            filename: "master-services-agreement.docx",
            page: 3,
            score: 0.0331,
            text: "Either party may terminate on 60 days notice.",
            highlights: ["Either party may <em>terminate</em> on 60 days notice."],
          },
        ],
      };
    }) satisfies Handler,
  });
  await page.goto("/search");
  await page.getByPlaceholder(/termination notice period/).fill("termination");
  await page.getByRole("button", { name: "Search", exact: true }).click();

  const result = page.getByRole("link", { name: /master-services-agreement\.docx/ });
  await expect(result).toHaveAttribute("href", "/documents/doc-2");
  await expect(page.locator("mark")).toHaveText("terminate");
  expect(body.query).toBe("termination");
});

test("runs a search from a ?q= link", async ({ page }) => {
  await mockApi(page, { "POST /api/search": { results: [] } });
  await page.goto("/search?q=invoice");
  await expect(page.getByRole("textbox")).toHaveValue("invoice");
  await expect(page.getByText("No results.")).toBeVisible();
});
