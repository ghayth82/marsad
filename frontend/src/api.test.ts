import { describe, expect, it } from "vitest";
import { unreachable } from "./api";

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
