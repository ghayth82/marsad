import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

// عامل الخدمة: اسم الذاكرة ببصمة البناء، وكل ذاكرة أقدم تُحذف عند التفعيل (لا تتراكم نسخ الواجهة)
describe("sw.js", () => {
  const src = readFileSync(new URL("../public/sw.js", import.meta.url), "utf-8");
  it("versions the shell cache per build", () => {
    expect(src).toContain('const BUILD = "__BUILD__"');
    expect(src).toContain("marsad-shell-${BUILD}");
    expect(src).not.toContain('"marsad-shell-v1"');
  });
  it("deletes caches of other builds on activate and caps entries", () => {
    expect(src).toMatch(/filter\(\(k\) => k !== SHELL && k !== SHARE\)/);
    expect(src).toContain("MAX_ENTRIES");
  });
});
