import { expect, test } from "@playwright/test";
import { mockApi, trackPageErrors } from "./mock-api";

test("dashboard loads and links to the key pages", async ({ page, isMobile }) => {
  const errors = trackPageErrors(page);
  await mockApi(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: /Your documents,\s*understood/ })).toBeVisible();

  const openNav = async () => {
    if (isMobile) await page.getByRole("button", { name: "Open menu" }).click();
    return isMobile ? page.locator("aside").last() : page.locator("aside").first();
  };

  for (const [label, path, heading] of [
    ["Documents", "/documents", "Documents"],
    ["AI Chat", "/chat", "AI Document Chat"],
    ["Search", "/search", "Search"],
  ] as const) {
    await (await openNav()).getByRole("link", { name: label, exact: true }).click();
    await expect(page).toHaveURL(path);
    await expect(page.getByRole("heading", { level: 1, name: heading, exact: true })).toBeVisible();
  }
  expect(errors).toEqual([]);
});
