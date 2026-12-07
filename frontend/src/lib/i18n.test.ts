import { describe, expect, it } from "vitest";
import { countAr, dayStart, fmtDateAr, fmtDateTimeAr, W } from "./i18n";

describe("العدد والمعدود", () => {
  it("المصادر بكل الصيغ", () => {
    const c = (n: number) => countAr(n, W.source);
    expect(c(1)).toBe("مصدر واحد");
    expect(c(2)).toBe("مصدران");
    expect(c(3)).toBe("3 مصادر");
    expect(c(10)).toBe("10 مصادر");
    expect(c(11)).toBe("11 مصدرًا");
    expect(c(99)).toBe("99 مصدرًا");
    expect(c(100)).toBe("100 مصدر");
    expect(c(102)).toBe("102 مصدر");
    expect(c(103)).toBe("103 مصادر");
    expect(c(111)).toBe("111 مصدرًا");
    expect(c(1500)).toBe("1,500 مصدر");
    expect(c(0)).toBe("0 مصادر");
  });

  it("المؤنث والصفر المخصص", () => {
    expect(countAr(1, W.item)).toBe("مادة واحدة");
    expect(countAr(3, W.item)).toBe("3 مواد");
    expect(countAr(7, W.day)).toBe("7 أيام");
    expect(countAr(0, { ...W.result, zero: "لا نتائج" })).toBe("لا نتائج");
  });
});

describe("التاريخ يوم/شهر/سنة", () => {
  it("بتوقيت الجهاز", () => {
    const d = new Date(2026, 11, 8, 15, 5);
    expect(fmtDateAr(d)).toBe("8/12/2026");
    expect(fmtDateAr(d.toISOString())).toBe("8/12/2026");
    expect(fmtDateTimeAr(d)).toBe("8/12/2026، 3:05 م");
    expect(fmtDateTimeAr(new Date(2026, 0, 2, 0, 30))).toBe("2/1/2026، 12:30 ص");
  });
  it("الفارغ وغير الصالح", () => {
    expect(fmtDateAr(null)).toBe("—");
    expect(fmtDateAr("not a date")).toBe("—");
  });
  it("بداية اليوم وأمس", () => {
    const now = new Date(2026, 2, 1, 10);
    expect(dayStart(0, now).getDate()).toBe(1);
    expect(dayStart(1, now).getMonth()).toBe(1); // آخر فبراير
  });
});
