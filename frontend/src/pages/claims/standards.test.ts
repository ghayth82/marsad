import { describe, expect, it } from "vitest";
import { orderItems } from "../../components/Prepublish";
import { moveSel } from "./ApprovalDesk";
import { shareText } from "./ClaimTools";
import { labelFull, steps, sublabelsFor, type Glossary } from "./Standards";

const g: Glossary = { glossary: [], sublabels: { "ساخر": ["مضلل"], "مجتزأ / خارج السياق": ["مضلل", "صحيح جزئيًا"] } };

describe("معايير النشر على بطاقة الادّعاء", () => {
  it("خطوات العمل: الأدلة ← الحكم ← قبل النشر ← الاعتماد", () => {
    expect(steps({ evidence: [], proposals: [], has_approved: false }, null).map((s) => s.state)).toEqual(["now", "todo", "todo", "todo"]);
    expect(steps({ evidence: [1], proposals: [], has_approved: false }, null).map((s) => s.state)).toEqual(["done", "now", "todo", "todo"]);
    expect(steps({ evidence: [1], proposals: [1], has_approved: false }, false).map((s) => s.state)).toEqual(["done", "done", "now", "todo"]);
    expect(steps({ evidence: [1], proposals: [1], has_approved: false }, true).map((s) => s.state)).toEqual(["done", "done", "done", "now"]);
    expect(steps({ evidence: [1], proposals: [], has_approved: true }, null).every((s) => s.state === "done")).toBe(true);
    // حكم مقترح دون أي دليل: «تُخطّيت» لا ✓
    expect(steps({ evidence: [], proposals: [1], has_approved: false }, false)[0].state).toBe("skipped");
  });
  it("الوصف الإضافي يصح مع أحكامه فقط", () => {
    expect(sublabelsFor(g, "مضلل")).toEqual(["ساخر", "مجتزأ / خارج السياق"]);
    expect(sublabelsFor(g, "صحيح")).toEqual([]);
    expect(labelFull({ label: "مضلل", sublabel: "ساخر" })).toBe("مضلل (ساخر)");
  });
  it("نص المشاركة: إشعار التصحيح، ولا «درجة الدليل» في النص العام (القالب الواحد)", () => {
    const d = { claim: "س", label: "مفبرك", grade: "قاطع", explanation: "", date: "1/1/2026", org: "مرصد",
      how: "تحققنا بدليل قاطع من الأرشيف.", correction: "تصحيح بتاريخ 2/1/2026: كان الحكم «صحيح» وصار «مفبرك»." };
    const t = shareText(d, "");
    expect(t).toContain("تصحيح بتاريخ");
    expect(t).not.toContain("درجة الدليل");
    expect(shareText({ ...d, how: "" }, "")).not.toContain("درجة الدليل");
  });
  it("قبل النشر: البنود ذات التنبيهات أولًا", () => {
    const items = [{ key: "a", hints: [] }, { key: "b", hints: [1] }, { key: "c", hints: [] }];
    expect(orderItems(items).map((i) => i.key)).toEqual(["b", "a", "c"]);
  });
  it("مكتب الاعتماد: التنقل بلوحة المفاتيح لا يخرج عن القائمة", () => {
    expect(moveSel(0, "ArrowDown", 3)).toBe(1);
    expect(moveSel(2, "j", 3)).toBe(2);
    expect(moveSel(0, "k", 3)).toBe(0);
    expect(moveSel(1, "x", 3)).toBe(1);
  });
});
