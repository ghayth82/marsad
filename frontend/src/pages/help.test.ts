import { describe, expect, it } from "vitest";
import { PAGE_INTRO } from "../hints/data";
import { SECTIONS } from "./Help";

const topicOf = (path: string) => PAGE_INTRO.find(([p]) => (p === "/" ? path === "/" : path.startsWith(p)))?.[2];

describe("«؟» يفتح قسم الدليل الخاص بكل تبويب", () => {
  it("كل قسم في تعريفات الصفحات موجود في الدليل", () => {
    const ids = new Set(SECTIONS.map((s) => s.id));
    for (const [, , t] of PAGE_INTRO) expect(ids.has(t)).toBe(true);
  });
  it("أدوات التحقق لكل منها قسمها، وبناء القصة والصوت والرصد أقسامها", () => {
    const tools = ["tips", "figures", "promises", "transcripts", "archive", "workflow", "corrections"].map((t) => topicOf(`/tools/${t}`));
    expect(new Set(tools).size).toBe(tools.length);
    expect(topicOf("/story-builder")).toBe("story-builder");
    expect(SECTIONS.find((s) => s.id === topicOf("/audio-lab"))!.body[0]).toContain("التسجيل");
    expect(SECTIONS.find((s) => s.id === topicOf("/live"))!.body[0]).toContain("لتقرأه");
  });
});
