import { describe, expect, it } from "vitest";
import { cn, formatBytes, titleCase } from "@/lib/utils";

describe("formatBytes", () => {
  it.each([
    [0, "0 B"],
    [512, "512 B"],
    [2048, "2.0 KB"],
    [5 * 1024 * 1024, "5.0 MB"],
    [3 * 1024 ** 3, "3.0 GB"],
    [2 * 1024 ** 4, "2048.0 GB"],
  ])("formats %d as %s", (bytes, expected) => {
    expect(formatBytes(bytes)).toBe(expected);
  });
});

describe("titleCase", () => {
  it("turns snake, kebab and dotted keys into words", () => {
    expect(titleCase("financial_statement")).toBe("Financial Statement");
    expect(titleCase("purchase-order")).toBe("Purchase Order");
    expect(titleCase("needs.review")).toBe("Needs Review");
  });

  it("shows a dash for empty values", () => {
    expect(titleCase(null)).toBe("—");
    expect(titleCase(undefined)).toBe("—");
    expect(titleCase("")).toBe("—");
  });
});

describe("cn", () => {
  it("merges conflicting tailwind classes, last one wins", () => {
    expect(cn("px-2 py-1", false && "hidden", "px-4")).toBe("py-1 px-4");
  });
});
