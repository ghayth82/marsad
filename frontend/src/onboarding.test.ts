// فحوص سهولة الاستخدام والإتاحة (24 ديسمبر، الدفعة الثانية)
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { parseTimeAr } from "./ui/DateField";
import { ALIASES, sectionTitle } from "./nav";

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    if (statSync(p).isDirectory()) return sources(p);
    return /\.tsx$/.test(n) && !/\.test\./.test(n) ? [p] : [];
  });
}
const SRC = join(__dirname);

describe("التواريخ يوم/شهر/سنة في كل مكان", () => {
  it("لا حقل تاريخ من المتصفح خارج DateField (يعرض شهر/يوم في بعض الأجهزة)", () => {
    const bad = sources(SRC).filter((f) => !f.endsWith(join("ui", "DateField.tsx")))
      .filter((f) => /type="(date|datetime-local)"/.test(readFileSync(f, "utf-8")));
    expect(bad).toEqual([]);
  });
  it("الساعة س:د بنظام 24 ساعة", () => {
    expect(parseTimeAr("14:30")).toBe("14:30");
    expect(parseTimeAr("1430")).toBe("14:30");
    expect(parseTimeAr("2")).toBe("02:00");
    expect(parseTimeAr("٩:٠٥")).toBe("09:05");
    expect(parseTimeAr("25:00")).toBe("");
  });
});

describe("نوافذ التأكيد", () => {
  it("لا نافذة confirm() ولا prompt() من المتصفح: نافذة البرنامج تتبع الخط والاتجاه", () => {
    const bad = sources(SRC).filter((f) => /(window\.|[^.\w])(confirm|prompt)\(/.test(readFileSync(f, "utf-8")
      .replace(/\/\/.*$/gm, "").replace(/useConfirm\(|askConfirm\(|confirm\(\{/g, "")));
    expect(bad).toEqual([]);
  });
});

describe("صفحة غير موجودة", () => {
  it("العنوان «الصفحة غير موجودة» لا «الرئيسية»", () => {
    expect(sectionTitle("/no-such-page", false)).toBe("الصفحة غير موجودة");
    expect(sectionTitle("/", false)).toBe("الرئيسية");
  });
  it("روابط قريبة تتحول إلى مكانها", () => {
    expect(ALIASES["/learn"]).toBe("/training");
    expect(ALIASES["/visual-lab"]).toBe("/media-lab");
  });
});
