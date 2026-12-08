import { describe, expect, it } from "vitest";
import { hoursAr, kindsAr, pct, summary } from "./campaignsLib";

describe("الحملات المنسّقة", () => {
  it("يلخّص المجموعة بعدد صحيح", () => {
    expect(summary({ accounts_count: 5, size: 6, span_text: "40 دقيقة" })).toBe("6 منشورات · 5 حسابات · خلال 40 دقيقة");
    expect(summary({ accounts_count: 2, size: 2, span_text: "دقيقة واحدة" })).toBe("منشوران · حسابان · خلال دقيقة واحدة");
    expect(summary({ accounts_count: 12, size: 15, span_text: "3 ساعات" })).toBe("15 منشورًا · 12 حسابًا · خلال 3 ساعات");
  });
  it("النسبة والمصادر والنافذة", () => {
    expect(pct(0.834)).toBe("83٪");
    expect(pct(2)).toBe("100٪");
    expect(kindsAr(["social", "rss", "sitemap", "x"])).toBe("منصات التواصل، مواقع إخبارية، مصادر أخرى");
    expect(hoursAr(6)).toBe("6 ساعات");
    expect(hoursAr(1)).toBe("ساعة واحدة");
  });
});
