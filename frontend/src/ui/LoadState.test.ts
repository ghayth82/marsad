import { describe, expect, it } from "vitest";
import { ApiError } from "../api";
import { createGuard, isFem, isNotFound, phaseOf } from "./LoadState";

describe("phaseOf", () => {
  it("التحميل ثم الخطأ ثم الجاهز", () => {
    expect(phaseOf({ data: null, error: null, loading: true })).toBe("loading");
    expect(phaseOf({ data: null, error: "x", loading: false })).toBe("error");
    expect(phaseOf({ data: [], error: null, loading: false })).toBe("ready");
  });
  it("الخطأ لا يُخفي ما حُمّل من قبل", () => {
    expect(phaseOf({ data: [1], error: "x", loading: false })).toBe("ready");
  });
  it("غير موجود", () => {
    expect(phaseOf({ data: null, error: null, loading: false, notFound: true })).toBe("notfound");
  });
});

describe("isNotFound", () => {
  it("404 و422 فقط", () => {
    expect(isNotFound(new ApiError(404, ""))).toBe(true);
    expect(isNotFound(new ApiError(422, ""))).toBe(true);
    expect(isNotFound(new ApiError(500, ""))).toBe(false);
    expect(isNotFound(new Error("x"))).toBe(false);
  });
});

describe("createGuard", () => {
  it("النقر المزدوج لا ينفّذ مرتين", async () => {
    const g = createGuard();
    let n = 0;
    let release!: () => void;
    const slow = () => new Promise<void>((r) => { n++; release = r; });
    const a = g.run(slow);
    const b = g.run(slow);
    expect(await b).toBeUndefined();
    expect(n).toBe(1);
    release();
    await a;
    expect(g.busy).toBe(false);
    await g.run(async () => { n++; });
    expect(n).toBe(2);
  });
  it("يتحرر بعد الخطأ", async () => {
    const g = createGuard();
    await expect(g.run(async () => { throw new Error("x"); })).rejects.toThrow("x");
    expect(g.busy).toBe(false);
  });
});

describe("«غير موجود» بجنس الاسم", () => {
  it("المؤنث بتاء مربوطة: «القصة غير موجودة»، والمذكر كما هو", () => {
    expect(isFem("القصة")).toBe(true);
    expect(isFem("المجموعة")).toBe(true);
    expect(isFem("المسودة")).toBe(true);
    expect(isFem("الشائعة")).toBe(true);
    expect(isFem("التحقيق")).toBe(false);
    expect(isFem("الخبر")).toBe(false);
  });
});
