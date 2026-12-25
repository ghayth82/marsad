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
  it("keeps only the previous build's cache on activate (open tabs still find their old chunks) and caps entries", () => {
    expect(src).toContain("shells.slice(-1)");
    expect(src).toMatch(/new Set\(\[SHELL, SHARE/);
    expect(src).toContain("MAX_ENTRIES");
  });
  it("never replaces the app shell with a server-rendered page (certificate, public bulletin)", () => {
    expect(src).toContain('const SERVER_PAGES = ["/public/", "/certificate/"');
    expect(src).toMatch(/isAppRoute\(url\.pathname\)/);
    expect(src).toMatch(/isShell\(html\)/);
    const isAppRoute = new Function("path", src.match(/const SERVER_PAGES = [^;]+;/)![0] + " return !SERVER_PAGES.some((p) => path.startsWith(p));");
    expect(isAppRoute("/certificate/verify/ABC")).toBe(false);
    expect(isAppRoute("/public/bulletins/3")).toBe(false);
    expect(isAppRoute("/claims")).toBe(true);
  });
});
