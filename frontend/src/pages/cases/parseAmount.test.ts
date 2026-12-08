import { describe, expect, it } from "vitest";
import { parseAmount } from "./Cases";
import { reviewRule } from "../claims/ClaimTools";

describe("parseAmount", () => {
  it("يفهم الأرقام العربية والفواصل", () => {
    expect(parseAmount("١٢٬٥٠٠٫٧٥")).toBe(12500.75);
    expect(parseAmount("12,500.75")).toBe(12500.75);
    expect(parseAmount("1.234,5")).toBe(1234.5);
    expect(parseAmount("12,5")).toBe(12.5);
    expect(parseAmount("7,000")).toBe(7000);
    expect(parseAmount("5000 دينار")).toBe(5000);
    expect(Number.isNaN(parseAmount("كثير"))).toBe(true);
  });
});

describe("reviewRule", () => {
  it("يتبع الإعداد الفعلي", () => {
    expect(reviewRule({ four_eyes: true, approvers: 2 }, false)).toContain("مفعّلة");
    expect(reviewRule({ four_eyes: true, approvers: 1 }, false)).toContain("تنبيه صريح");
    expect(reviewRule({ four_eyes: false, approvers: 2 }, false)).toContain("متوقفة");
    expect(reviewRule({ four_eyes: false, approvers: 2 }, true)).toContain("مراجع ثانٍ");
  });
});
