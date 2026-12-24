import { describe, expect, it } from "vitest";
import { countAr, dayStart, durationAr, fmtDateAr, fmtDateTimeAr, sizeAr, tzAr, W } from "./i18n";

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
    expect(c(0)).toBe("لا مصادر");
  });

  it("المؤنث والصفر المخصص", () => {
    expect(countAr(1, W.hour)).toBe("ساعة واحدة");
    expect(countAr(1, W.item)).toBe("خبر واحد");
    expect(countAr(3, W.item)).toBe("3 أخبار");
    expect(countAr(7, W.day)).toBe("7 أيام");
    expect(countAr(0, { ...W.result, zero: "لم نجد شيئًا" })).toBe("لم نجد شيئًا");
  });

  it("الصفر و1 و2 و3–10 و11–99 و100+ لكل المعدودات الشائعة", () => {
    expect(countAr(0, W.item)).toBe("لا أخبار");
    expect(countAr(0, W.post)).toBe("لا منشورات");
    expect(countAr(1, W.verdict)).toBe("حكم واحد");
    expect(countAr(2, W.claim)).toBe("شائعتان");
    expect(countAr(1, W.claim)).toBe("شائعة واحدة");
    expect(countAr(11, W.claim)).toBe("11 شائعة");
    expect(countAr(3, W.claim)).toBe("3 شائعات");
    expect(countAr(5, W.item)).toBe("5 أخبار");
    expect(countAr(7, W.day)).toBe("7 أيام");
    expect(countAr(11, W.post)).toBe("11 منشورًا");
    expect(countAr(30, W.day)).toBe("30 يومًا");
    expect(countAr(100, W.item)).toBe("100 خبر");
    expect(countAr(105, W.row)).toBe("105 صفوف");
    expect(countAr(250, W.row)).toBe("250 صفًا");
  });
});

describe("الحجم والمدة والتوقيت", () => {
  it("حجم الملف بأسلوب واحد", () => {
    expect(sizeAr(8 * 1024)).toBe("8 كيلوبايت");
    expect(sizeAr(100)).toBe("1 كيلوبايت");
    expect(sizeAr(35 * 1024 * 1024)).toBe("35 ميغابايت");
    expect(sizeAr(2.5 * 1024 * 1024)).toBe("2.5 ميغابايت");
    expect(sizeAr(1.2 * 1024 ** 3)).toBe("1.2 غيغابايت");
  });
  it("المدة بكلمات", () => {
    expect(durationAr(0.1)).toBe("6 دقائق");
    expect(durationAr(0.001)).toBe("أقل من دقيقة");
    expect(durationAr(3)).toBe("3 ساعات");
    expect(durationAr(1)).toBe("ساعة واحدة");
    expect(durationAr(72)).toBe("3 أيام");
    expect(durationAr(null)).toBe("—");
  });
  it("اسم المنطقة الزمنية", () => {
    expect(tzAr("Asia/Amman")).toBe("عمّان");
    expect(tzAr("Pacific/Fiji")).toBe("Pacific/Fiji");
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

import { agoAr, agoCount } from "./i18n";
describe("«قبل» بالمعدود المجرور", () => {
  it("قبل دقيقة، قبل ساعتين، قبل 5 أيام، قبل 12 دقيقة", () => {
    const now = Date.parse("2026-12-24T12:00:00Z");
    expect(agoAr(new Date(now - 12 * 60000), now)).toBe("قبل 12 دقيقة");
    expect(agoAr(new Date(now - 2 * 3600000), now)).toBe("قبل ساعتين");
    expect(agoAr(new Date(now - 5 * 86400000), now)).toBe("قبل 5 أيام");
    expect(agoAr(new Date(now - 60000), now)).toBe("قبل دقيقة");
    expect(agoAr(new Date(now - 10000), now)).toBe("الآن");
    expect(agoCount(2, W.day)).toBe("يومين");
  });
});
