import { describe, expect, it } from "vitest";
import { isJob, progressText, withJob } from "./jobs";

describe("مهام الخلفية", () => {
  it("نص التقدّم", () => {
    expect(progressText({ id: "a", status: "running", percent: 40, total: 100, done: 40 })).toBe("جارٍ الاستيراد: 40%");
    expect(progressText({ id: "a", status: "running", done: 12000 })).toBe("جارٍ الاستيراد: 12,000 صف");
    expect(progressText({ id: "a", status: "running" })).toBe("جارٍ الاستيراد…");
  });
  it("الرد العادي يمر كما هو، والمهمة المنتهية تعيد نتيجتها", async () => {
    expect(isJob({ added: 3 })).toBe(false);
    expect(await withJob({ added: 3 }, () => {})).toEqual({ added: 3 });
    expect(await withJob({ job: "x", id: "x", status: "done", result: { entries: 5 } }, () => {})).toEqual({ entries: 5 });
    await expect(withJob({ job: "x", id: "x", status: "error", error: "فشل" }, () => {})).rejects.toThrow("فشل");
  });
});
