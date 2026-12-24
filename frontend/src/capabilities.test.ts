import { describe, expect, it } from "vitest";
import { shortHint } from "./hints/HintLayer";
import { activeTab } from "./nav";

describe("قدرات 24 ديسمبر", () => {
  it("العربية الميسّرة: التلميح جملته الأولى", () => {
    expect(shortHint("يرتب الأخبار بما فيها مما يُفحص. الترتيب لا يحكم على الصحة.")).toBe("يرتب الأخبار بما فيها مما يُفحص.");
    expect(shortHint("قصير")).toBe("قصير");
  });
  it("الصفحات الجديدة تتبع أقسامها", () => {
    expect(activeTab("/live-session/3")).toBe("/audio-lab");
    expect(activeTab("/mission")).toBe("/tools");
    expect(activeTab("/my-day")).toBe("/me");
    expect(activeTab("/first-check")).toBe("/training");
  });
});
