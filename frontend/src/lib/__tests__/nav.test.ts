import { describe, expect, it } from "vitest";
import { NAV_ITEMS, navFor } from "@/lib/nav";

describe("navFor", () => {
  it("matches the dashboard only on the root path", () => {
    expect(navFor("/")?.label).toBe("Dashboard");
    expect(navFor("/unknown")).toBeUndefined();
  });

  it("matches nested routes to their section", () => {
    expect(navFor("/documents")?.href).toBe("/documents");
    expect(navFor("/documents/abc-123")?.href).toBe("/documents");
    expect(navFor("/chat")?.label).toBe("AI Chat");
  });

  it("prefers the longest matching href", () => {
    // "/document-types" also starts with "/document", it must not resolve to Documents
    expect(navFor("/document-types")?.href).toBe("/document-types");
  });

  it("has unique hrefs", () => {
    const hrefs = NAV_ITEMS.map((n) => n.href);
    expect(new Set(hrefs).size).toBe(hrefs.length);
  });
});
