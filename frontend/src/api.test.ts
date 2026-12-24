import { describe, expect, it } from "vitest";
import { idempotencyKey, unreachable } from "./api";

describe("انقطاع الخادم أثناء العمل", () => {
  it("الشبكة والبوابة انقطاع؛ خطأ الخادم الداخلي والمشغول ليسا انقطاعًا", () => {
    expect(unreachable(0)).toBe(true);
    expect(unreachable(502)).toBe(true);
    expect(unreachable(504)).toBe(true);
    expect(unreachable(500)).toBe(false);
    expect(unreachable(503)).toBe(false);
    expect(unreachable(200)).toBe(false);
  });
});

describe("ضغطتان على زر واحد = طلب واحد", () => {
  it("الطلب المطابق يحمل المفتاح نفسه، والمختلف مفتاحًا آخر", () => {
    const a = idempotencyKey("POST", "/api/claims", '{"text":"س"}', 1000);
    expect(idempotencyKey("POST", "/api/claims", '{"text":"س"}', 1100)).toBe(a);
    expect(idempotencyKey("POST", "/api/claims", '{"text":"ص"}', 1100)).not.toBe(a);
    expect(idempotencyKey("POST", "/api/cases", '{"text":"س"}', 1100)).not.toBe(a);
  });
});
