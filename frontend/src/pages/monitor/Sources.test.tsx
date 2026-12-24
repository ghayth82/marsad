import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { OutletRow } from "./Sources";

const o = { id: 7, name: "موقع تجريبي", kind: "news", country: "عمان", website: "", logo_url: "", tags: ["محلي"], items: 3,
  sources: [{ id: 1, url: "https://x.test/rss", kind: "rss", kind_ar: "خلاصة الأخبار (RSS)", read_url: "", title: "", tags: [], check_minutes: 15,
    active: false, status: "paused" as const, last_checked_at: null, last_item_at: null, last_error: "", silent: false }] };
const run = async () => {};

describe("صفحة المصادر مع آلاف الجهات", () => {
  it("الصف المغلق يرسم الملخص فقط، لا الجدول ولا قائمة البلد", () => {
    const html = renderToStaticMarkup(<OutletRow o={o} manage initiallyOpen={false} run={run} />);
    expect(html).toContain("موقع تجريبي");
    expect(html).not.toContain("<table");
    expect(html).not.toContain("<select");
  });
  it("المفتوح يرسم التفاصيل، ويُبقي البلد القديم ظاهرًا، والحالة باسمها الموحّد", () => {
    const html = renderToStaticMarkup(<OutletRow o={o} manage initiallyOpen run={run} />);
    expect(html).toContain("<table");
    expect(html).toContain('<option value="عمان" selected="">عمان</option>');
    expect(html).toContain("سلطنة عُمان");
    expect(html).toContain("موقوف يدويًا");
  });
});
