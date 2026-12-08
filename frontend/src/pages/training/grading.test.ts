import { describe, expect, it } from "vitest";
import { DEFAULT_RUBRIC, dueIso, normalizeCode, resultPill, resultText, rubricError, rubricTotal, splitDue } from "./grading";

describe("معايير التصحيح", () => {
  it("المجموع الافتراضي 100", () => expect(rubricTotal(DEFAULT_RUBRIC)).toBe(100));
  it("ترفض الاسم الفارغ والحد الخاطئ والآلي المكرر", () => {
    expect(rubricError([])).toMatch("معيارًا");
    expect(rubricError([{ name: " ", max: 10, auto: null }])).toMatch("اسم المعيار 1");
    expect(rubricError([{ name: "التعليل", max: 0, auto: null }])).toMatch("بين 1 و100");
    expect(rubricError([{ name: "أ", max: 10, auto: "verdict" }, { name: "ب", max: 10, auto: "verdict" }])).toMatch("مرة واحدة");
    expect(rubricError(DEFAULT_RUBRIC)).toBe("");
  });
});

describe("نتيجة الطالب", () => {
  it("النسبة أو الحالة، مع التأخير", () => {
    expect(resultText({ status: "graded", percent: 82.5, late: false, answered: 2, total: 2 })).toBe("82.5 / 100");
    expect(resultText({ status: "pending", percent: null, late: true, answered: 2, total: 2 })).toBe("بانتظار التصحيح · متأخر");
    expect(resultPill({ status: "missing", percent: null, late: false, answered: 0, total: 2 })).toBe("p-bad");
    expect(resultPill({ status: "graded", percent: 90, late: false, answered: 2, total: 2 })).toBe("p-ok");
  });
});

describe("إعادة التصحيح وغير المسلَّم", () => {
  it("الدرجة السابقة ظاهرة مع «يُعاد التصحيح»", () =>
    expect(resultText({ status: "regrade", percent: 52.5, late: false, answered: 2, total: 2 })).toBe("52.5 / 100 · يُعاد التصحيح"));
  it("انتهى الموعد دون تسليم: صفر", () => {
    const r = { status: "zero" as const, percent: 0, late: false, answered: 0, total: 1, unsubmitted: true };
    expect(resultText(r)).toBe("0 / 100 · لم يُسلَّم");
    expect(resultPill(r)).toBe("p-bad");
  });
});

describe("الرمز والموعد", () => {
  it("الرمز بأحرف صغيرة ومسافات", () => expect(normalizeCode(" ab3-k9z ")).toBe("AB3K9Z"));
  it("الموعد ذهابًا وإيابًا بالتوقيت المحلي", () => {
    const iso = dueIso("2026-12-20", "14:30")!;
    expect(splitDue(iso)).toEqual(["2026-12-20", "14:30"]);
    expect(dueIso("", "10:00")).toBeNull();
    expect(splitDue(dueIso("2026-12-20", ""))).toEqual(["2026-12-20", "23:59"]);
  });
});
