import { describe, expect, it } from "vitest";
import { GOVS, VIEW, bins, labelAt, level, pathOf, project, shade } from "./jordanMap";
import { applyFormat, blocks, boldParts, htmlToMd, mdToHtml } from "./format";
import { splitWords } from "./Seasons";

describe("خريطة الأردن المبسّطة", () => {
  it("المحافظات الاثنتا عشرة كلها، وكل شكل مغلق داخل مساحة الرسم", () => {
    expect(GOVS.map((g) => g.name).sort()).toEqual(["إربد", "البلقاء", "الزرقاء", "الطفيلة", "العقبة", "الكرك", "المفرق", "جرش", "عجلون", "عمّان", "مادبا", "معان"].sort());
    for (const g of GOVS) {
      expect(pathOf(g)).toMatch(/^M[\d.]+,[\d.]+(L[\d.]+,[\d.]+)+Z$/);
      for (const pt of g.pts) {
        const [x, y] = project(pt);
        expect(x).toBeGreaterThanOrEqual(0); expect(x).toBeLessThanOrEqual(VIEW.w);
        expect(y).toBeGreaterThanOrEqual(0); expect(y).toBeLessThanOrEqual(VIEW.h);
      }
      const [lx, ly] = labelAt(g);
      expect(lx).toBeGreaterThan(0); expect(ly).toBeGreaterThan(0);
    }
  });

  it("الشمال أعلى والشرق يمين: إربد فوق العقبة، والمفرق شرق عجلون", () => {
    const at = (n: string) => labelAt(GOVS.find((g) => g.name === n)!);
    expect(at("إربد")[1]).toBeLessThan(at("العقبة")[1]);
    expect(at("المفرق")[0]).toBeGreaterThan(at("عجلون")[0]);
  });

  it("فئات التدرج: الصفر وحده، ثم حتى أربع فئات تغطي حتى الأكبر", () => {
    expect(bins(0)).toEqual([]);
    expect(bins(1)).toEqual([{ from: 1, to: 1 }]);
    expect(bins(3)).toEqual([{ from: 1, to: 1 }, { from: 2, to: 2 }, { from: 3, to: 3 }]);
    const b = bins(17);
    expect(b.length).toBeLessThanOrEqual(4);
    expect(b[0].from).toBe(1); expect(b[b.length - 1].to).toBe(17);
    expect(level(0, b)).toBe(0); expect(level(1, b)).toBe(1); expect(level(17, b)).toBe(b.length);
    expect(shade(0, 4)).toBe("var(--sf2)");
    expect(shade(4, 4)).toContain("100%");
  });
});

describe("تنسيق النشرة", () => {
  it("فقرات وقوائم، والسطر المزاح يُلحق بالبند", () => {
    expect(blocks("مقدمة\n- أول\n  كيف تحققنا: اتصلنا\n- ثانٍ\n\nخاتمة")).toEqual([
      { kind: "p", text: "مقدمة" }, { kind: "list", items: ["أول — كيف تحققنا: اتصلنا", "ثانٍ"] }, { kind: "p", text: "خاتمة" }]);
  });
  it("العريض بين نجمتين", () => {
    expect(boldParts("الحكم **مضلل** اليوم")).toEqual([{ text: "الحكم ", bold: false }, { text: "مضلل", bold: true }, { text: " اليوم", bold: false }]);
  });
  it("أزرار التنسيق: عريض حول التحديد، وبند في أول السطر مرة واحدة", () => {
    expect(applyFormat("أبجد هوز", 0, 4, "bold").text).toBe("**أبجد** هوز");
    const once = applyFormat("سطر\nثانٍ", 6, 6, "bullet");
    expect(once.text).toBe("سطر\n- ثانٍ");
    expect(applyFormat(once.text, 8, 8, "bullet").text).toBe("سطر\n- ثانٍ");
  });
  it("المحرر المرئي: النص المخزّن ← HTML ← النص نفسه، دون وسوم غير الفقرة والقائمة والعريض", () => {
    expect(mdToHtml("مقدمة **مهمة**\n- أول <b>\n- ثانٍ")).toBe("<p>مقدمة <b>مهمة</b></p><ul><li>أول &lt;b&gt;</li><li>ثانٍ</li></ul>");
    type N = { nodeType: number; nodeName: string; textContent: string | null; childNodes: N[] };
    const t = (s: string): N => ({ nodeType: 3, nodeName: "#text", textContent: s, childNodes: [] });
    const e = (name: string, ...kids: N[]): N => ({ nodeType: 1, nodeName: name, textContent: null, childNodes: kids });
    const root = e("DIV", e("P", t("مقدمة "), e("B", t("مهمة"))), e("UL", e("LI", t("أول")), e("LI", e("STRONG", t("ثانٍ")), t(" هنا"))),
      e("DIV", t("سطر جديد"), e("BR")), t("نص حر"));
    expect(htmlToMd(root)).toBe("مقدمة **مهمة**\n- أول\n- **ثانٍ** هنا\nسطر جديد\nنص حر");
  });
  it("كلمات المواسم بفاصلة عربية أو إنجليزية، دون تكرار", () => {
    expect(splitWords("توجيهي، نتائج التوجيهي, توجيهي\n امتحانات ")).toEqual(["توجيهي", "نتائج التوجيهي", "امتحانات"]);
  });
});
