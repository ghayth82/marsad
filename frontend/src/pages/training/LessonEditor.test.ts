import { describe, expect, it } from "vitest";
import { blankLesson, lessonProblems, toPayload } from "./LessonEditor";

const filled = () => {
  const d = blankLesson();
  d.title = "درس"; d.explain = ["شرح"]; d.example.material = "مادة";
  d.practice = d.practice.map((q, i) => ({ ...q, variants: q.variants.map((v, k) => ({ ...v, q: `س${i}${k}`, choices: ["أ", "ب", "", "د"], answer: 3 })) }));
  return d;
};

describe("محرّر الدروس", () => {
  it("يذكر ما ينقص الدرس الفارغ", () => {
    const p = lessonProblems(blankLesson());
    expect(p).toContain("اكتب عنوان الدرس.");
    expect(p.some((x) => x.includes("مادة المثال"))).toBe(true);
  });
  it("الدرس المكتمل بلا مشكلات، والخيار الفارغ يُحذف ويُعدَّل رقم الجواب", () => {
    const d = filled();
    expect(lessonProblems(d)).toEqual([]);
    const v = toPayload(d).practice[0].variants[0];
    expect(v.choices).toEqual(["أ", "ب", "د"]);
    expect(v.answer).toBe(2);
  });
  it("الجواب الصحيح على خيار فارغ خطأ واضح", () => {
    const d = filled();
    d.practice[1].variants[0].answer = 2;
    expect(lessonProblems(d)).toContain("السؤال 2، الصيغة 1: الخيار الصحيح فارغ.");
  });
  it("أقل من ثلاثة أسئلة يُرفض", () => {
    const d = filled();
    d.practice = d.practice.slice(0, 2);
    expect(lessonProblems(d).some((x) => x.includes("3 أسئلة"))).toBe(true);
  });
});
