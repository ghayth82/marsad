import { describe, expect, it } from "vitest";
import { layoutFooter, safeZone, shortUrl } from "./cardLayout";

/** قياس تقريبي: عرض الحرف نصف حجم الخط تقريبًا (يكفي لاختبار التخطيط دون متصفح). */
function fake() {
  return {
    font: "600 34px x",
    measureText(t: string) { const s = Number(/(\d+)px/.exec(this.font)?.[1] ?? 30); return { width: t.length * s * 0.55 }; },
  };
}
const font = (w: number, s: number) => `${w} ${s}px "Noto Sans Arabic"`;

describe("تذييل البطاقة (r5 B5، B6)", () => {
  const org = "المرصد الأردني المستقل للتحقق من الأخبار والمعلومات المضللة والشائعات";  // 70 حرفًا تقريبًا
  const url = "https://news.example.org/fact-check/2026/12/25/abdoun-bridge-collapse-video-is-from-genoa-2018";  // 90 حرفًا
  it("الجهة والرابط في سطرين منفصلين لا يتراكبان ولا يخرجان من الصورة", () => {
    const ctx = fake(); const max = 1080 - 160;
    const f = layoutFooter(ctx, `${org} · 25/12/2026`, url, max, 1080, false, font);
    expect(f.url).not.toBeNull();
    const ys = [...f.org.lines.map((l) => l.y), f.url!.y];
    expect(new Set(ys).size).toBe(ys.length);
    expect(Math.max(...f.org.lines.map((l) => l.y))).toBeLessThan(f.url!.y);
    ctx.font = font(600, f.org.size);
    for (const l of f.org.lines) expect(ctx.measureText(l.text).width).toBeLessThanOrEqual(max);
    ctx.font = font(600, 28);
    expect(ctx.measureText(f.url!.text).width).toBeLessThanOrEqual(max);
    expect(f.url!.y).toBeLessThanOrEqual(1080);
  });
  it("العمودية: كل التذييل فوق شريط الرد (1670 من 1920)", () => {
    const f = layoutFooter(fake(), `${org} · 25/12/2026`, url, 920, 1920, true, font);
    expect(f.url!.y).toBeLessThanOrEqual(safeZone(1920, true).bottom);
    expect(safeZone(1920, true).bottom).toBe(1670);
    expect(f.top).toBeGreaterThan(safeZone(1920, true).top);
  });
  it("الرابط الطويل يُختصر إلى النطاق", () => {
    const s = shortUrl(fake() as never, url, 400);
    expect(s.startsWith("news.example.org")).toBe(true);
    expect(s.endsWith("…")).toBe(true);
  });
});
