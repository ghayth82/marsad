import { describe, expect, it } from "vitest";
import { matchAr, normAr, searchTerms, stripPrefix } from "./arabic";

describe("المطابقة العربية", () => {
  it("السوابق الملتصقة", () => {
    for (const w of ["المدارس", "للمدارس", "والمدارس", "بالمدارس", "فالمدارس", "كالمدارس"]) expect(stripPrefix(normAr(w))).toBe("مدارس");
    expect(stripPrefix("وزير")).toBe("وزير");
    expect(searchTerms("المدارس الحكومية")).toEqual(["مدارس", "حكوميه"]);
  });
  it("«المدارس» تجد «للمدارس»، والهمزات لا تهم", () => {
    expect(matchAr("عطلة للمدارس يوم الأحد", "المدارس")).toBe(true);
    expect(matchAr("وزارة الصحة", "الصحه")).toBe(true);
    expect(matchAr("أسعار الأدوية", "اسعار الادويه")).toBe(true);
    expect(matchAr("وزارة الصحة", "التربية")).toBe(false);
  });
});
