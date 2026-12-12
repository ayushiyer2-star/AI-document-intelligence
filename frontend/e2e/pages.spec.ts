import { expect, test } from "@playwright/test";
import { mockApi, trackPageErrors, type Handler } from "./mock-api";

const PAGES = [
  "/", "/analytics", "/graph", "/documents", "/scan", "/chat", "/search", "/approvals", "/risk", "/workflows",
  "/integrations", "/document-types", "/evaluation", "/audit", "/system",
];

// Endpoints these pages call that the default mocks don't cover answer 404; every page must still render.
for (const path of PAGES) {
  test(`${path} renders without crashing`, async ({ page }) => {
    const errors = trackPageErrors(page);
    await mockApi(page);
    await page.goto(path);
    await expect(page.locator("main h1").first()).toBeVisible();
    await page.waitForLoadState("networkidle");
    expect(errors).toEqual([]);
  });
}

test("shows the API as offline when the backend is down", async ({ page }) => {
  await mockApi(page, { "GET /api/health": ((route) => route.abort("connectionrefused")) satisfies Handler });
  await page.goto("/");
  await expect(page.getByRole("link", { name: "API offline" })).toBeVisible();
});

test("shows healthy status when every service is up", async ({ page }) => {
  await mockApi(page);
  await page.goto("/");
  await expect(page.getByRole("link", { name: "All systems operational" })).toBeVisible();
});
