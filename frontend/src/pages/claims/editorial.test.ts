import { describe, expect, it } from "vitest";
import { VERDICT_LABELS, isFalseLabel } from "../../lib/verdicts";
import { dueText, firstName, labelPill, STATUS } from "./Rumors";
import { avatarInitial } from "../../components/UserMenu";
import { crisisLine } from "../../components/CrisisBanner";
import { sameRows, verdictLine } from "../../components/IntakeGuard";
import { verdictColor } from "./ClaimTools";
import { sizeAr } from "../../lib/i18n";

describe("Q2: السلم والفرز والمكررة", () => {
  it("«خطأ» حكم سادس بلونه الأحمر", () => {
    expect(VERDICT_LABELS).toEqual(["صحيح", "صحيح جزئيًا", "مضلل", "خطأ", "مفبرك", "غير مؤكد"]);
    expect(isFalseLabel("خطأ")).toBe(true);
    expect(labelPill("خطأ")).toBe("p-bad");
    expect(verdictColor("خطأ").tone).toBe("bad");
  });
  it("«أُغلقت (لا تستحق)» بدل «مرفوض» و«مدموجة»", () => {
    expect(STATUS.dismissed[1]).toBe("أُغلقت (لا تستحق)");
    expect(STATUS.merged[1]).toBe("مدموجة");
  });
  it("المهلة في الصف", () => {
    expect(dueText(3)).toBe("المهلة بعد 3 ساعات");
    expect(dueText(-2)).toBe("تجاوزت المهلة بساعتين");
    expect(dueText(5, true)).toContain("(افتراضية)");
    expect(dueText(null)).toBe("");
    expect(firstName("سارة الخطيب")).toBe("سارة");
  });
  it("حرف الحساب دون «ال»", () => {
    expect(avatarInitial("المدير")).toBe("م");
    expect(avatarInitial("سارة")).toBe("س");
  });
  it("شريط «حدث جارٍ»", () => {
    expect(crisisLine({ id: 1, title: "انهيار جسر عبدون", kind_ar: "كارثة", claims: 4, pending: 2, suggested: 0, link: "/crisis/1" }))
      .toBe("حدث جارٍ: انهيار جسر عبدون — 4 شائعات، 2 بانتظار الاعتماد");
  });
  it("الشبيهة: المختلفة في الرقم لا تُعدّ، والحكم المقترح يُقال مقترحًا", () => {
    const base = { id: 1, text: "x", status: "proposed", status_ar: "حكم مقترح", owner: "سارة", owner_role: "مُسندة إلى", verdict: "صحيح",
      verdict_status: "proposed", verdict_grade: "مؤشر قوي", link: "/claims/1", score: 0.8 };
    expect(sameRows({ similar: [base, { ...base, id: 2, differs_ar: "شبيهة لكن تختلف في: الرقم" }], denial: null }).map((r) => r.id)).toEqual([1]);
    expect(verdictLine(base)).toBe("حكم مقترح لم يُعتمد بعد: صحيح");
  });
  it("صفر بايت «لا شيء»", () => { expect(sizeAr(0)).toBe("لا شيء"); });
});
