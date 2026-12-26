import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { offlineFiles } from "../vite.config";

// «الدليل» و«التقط من الميدان» يعملان دون اتصال من أول فتح (شريط «لا اتصال» يعد بذلك): عامل الخدمة يحفظ ملفاتهما عند تثبيته
describe("offline pages precache", () => {
  it("lists the manual and field chunks with what they import, and their CSS", () => {
    const bundle = {
      "assets/index-a.js": { type: "chunk", imports: [], moduleIds: ["/x/src/main.tsx"], viteMetadata: { importedCss: new Set(["assets/index-a.css"]) } },
      "assets/ManualPage-b.js": { type: "chunk", imports: ["assets/index-a.js", "assets/md-c.js"], moduleIds: ["/x/src/pages/help/ManualPage.tsx"] },
      "assets/md-c.js": { type: "chunk", imports: [], moduleIds: ["/x/src/manual/s0.md"] },
      "assets/DeskTools-d.js": { type: "chunk", imports: [], moduleIds: ["C:\\x\\src\\pages\\deskx\\DeskTools.tsx"] },
      "assets/Other-e.js": { type: "chunk", imports: [], moduleIds: ["/x/src/pages/Other.tsx"] },
      "assets/index-a.css": { type: "asset" },
    };
    expect(offlineFiles(bundle)).toEqual(["/assets/DeskTools-d.js", "/assets/ManualPage-b.js", "/assets/index-a.css",
      "/assets/index-a.js", "/assets/md-c.js"]);
  });
  it("sw.js precaches the list written at build time", () => {
    const src = readFileSync(new URL("../public/sw.js", import.meta.url), "utf-8");
    expect(src).toContain("const OFFLINE = [];");
    expect(src).toMatch(/OFFLINE\.map\(\(u\) => c\.add\(u\)/);
  });
});
