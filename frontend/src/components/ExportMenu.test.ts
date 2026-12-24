import { describe, expect, it } from "vitest";
import { exportUrl } from "./ExportMenu";
import { shareText, verdictColor } from "../pages/claims/ClaimTools";

describe("رابط التصدير", () => {
  it("يضيف الصيغة ويُسقط القيم الفارغة", () => {
    expect(exportUrl("/api/export/claims", "xlsx", { from: "2026-12-01", to: "", status: undefined, q: "خبز" }))
      .toBe("/api/export/claims?fmt=xlsx&from=2026-12-01&q=%D8%AE%D8%A8%D8%B2");
  });
  it("يكمل رابطًا فيه معاملات", () => {
    expect(exportUrl("/api/stats/impact/export?days=7", "print", { auto: 1 })).toBe("/api/stats/impact/export?days=7&fmt=print&auto=1");
  });
});

describe("لون الحكم بمعناه", () => {
  it("المفبرك والكاذب والمضلل بالأحمر، والصحيح بالأخضر، والجزئي بالكهرماني", () => {
    for (const l of ["مفبرك", "كاذب", "مضلل"]) expect(verdictColor(l).tone).toBe("bad");
    expect(verdictColor("صحيح").tone).toBe("ok");
    for (const l of ["صحيح جزئيًا", "غير مثبت", "غير مؤكد"]) expect(verdictColor(l).tone).toBe("mid");
    expect(verdictColor("مفبرك").bg).not.toBe(verdictColor("صحيح").bg);
  });
  it("نص المشاركة: الحكم والحقيقة أولًا، ثم «يُتداول:»، والتاريخ (احتياطي إن لم يصل نص الخادم)", () => {
    const t = shareText({ claim: "رفع سعر الخبز", truth: "نفي رسمي.", label: "مفبرك", grade: "قاطع", explanation: "نفي رسمي.", date: "2026-12-08", org: "فريق التحقق" }, "");
    expect(t.split("\n")[0]).toBe("🔴 *مفبرك*: نفي رسمي.");
    expect(t.split("\n")[1]).toBe("يُتداول: «رفع سعر الخبز»");
    expect(t).toContain("2026-12-08");
    expect(t).not.toContain("درجة الدليل");
  });
  it("نص الخادم الجاهز يُستعمل كما هو، والرابط يُضاف مرة واحدة", () => {
    const d = { claim: "س", label: "مفبرك", grade: "قاطع", explanation: "", date: "", org: "", share: "🔴 *مفبرك*: لا أصل.\nيُتداول: «س»" };
    expect(shareText(d, "")).toBe(d.share);
    expect(shareText(d, "https://x.example/a").endsWith("\nhttps://x.example/a")).toBe(true);
  });
});

import { exportError, fileNameFrom, savedLabel } from "./ExportMenu";

describe("التنزيل وأين حُفظ", () => {
  it("يقرأ الاسم العربي من الترويسة", () => {
    expect(fileNameFrom(`attachment; filename="x.xlsx"; filename*=UTF-8''${encodeURIComponent("الادعاءات - 2026.xlsx")}`, "f"))
      .toBe("الادعاءات - 2026.xlsx");
    expect(fileNameFrom(null, "f.csv")).toBe("f.csv");
  });
  it("مسار النسخة: المجلد ← الاسم", () => {
    expect(savedLabel(encodeURIComponent("التقارير/ملف.xlsx"))).toEqual({ folder: "التقارير", name: "ملف.xlsx", rel: "التقارير/ملف.xlsx" });
    expect(savedLabel(null)).toBeNull();
  });
  it("الرد المرفوض رسالة عربية لا ملف", async () => {
    expect(await exportError(new Response(JSON.stringify({ detail: "Forbidden" }), { status: 403 }))).toContain("صلاحية");
    expect(await exportError(new Response(JSON.stringify({ detail: "الفترة غير صحيحة" }), { status: 422 }))).toBe("الفترة غير صحيحة");
    expect(await exportError(new Response("Internal Server Error", { status: 500 }))).toContain("تعذّر");
  });
});
