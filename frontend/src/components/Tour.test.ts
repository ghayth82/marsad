import { describe, expect, it } from "vitest";
import { tourStops } from "./Tour";

const all = () => true;
const journalist = (p: string) => ["monitor.view", "claims.create", "sources.view"].includes(p);

describe("الجولة التعريفية", () => {
  it("أول دخول بلا «جديد في البرنامج»، وتظهر عند إعادة الجولة", () => {
    expect(tourStops(all, { firstRun: true }).map((s) => s.title)).not.toContain("جديد في البرنامج");
    expect(tourStops(all).map((s) => s.title)).toContain("جديد في البرنامج");
  });
  it("المدير يرى «فعّل المساعد الذكي (اختياري)» و«صدّر أي قائمة»، والصحفي لا يراهما", () => {
    const a = tourStops(all, { firstRun: true }).map((s) => s.title);
    expect(a).toContain("فعّل المساعد الذكي (اختياري)");
    expect(a.some((t) => t.startsWith("صدّر أي قائمة"))).toBe(true);
    const j = tourStops(journalist, { firstRun: true }).map((s) => s.title);
    expect(j).not.toContain("فعّل المساعد الذكي (اختياري)");
  });
  it("المحطة الأخيرة بحسب الجهاز: «المزيد» على الهاتف، وزر المصباح على الحاسوب", () => {
    const ph = tourStops(all, { phone: true });
    const pc = tourStops(all, { phone: false });
    expect(ph[ph.length - 1].text).toContain("«المزيد»");
    expect(ph[ph.length - 1].text).not.toContain("زر المصباح");
    expect(pc[pc.length - 1].text).toContain("زر المصباح");
  });
});
