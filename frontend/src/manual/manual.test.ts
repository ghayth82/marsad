// دليل التدريب (27 ديسمبر): وحدات بمستوى وصلاحيات صريحة، «ابدأ هنا» لكل دور، بحث، و«؟» يفتح الوحدة المطابقة.
import { describe, expect, it } from "vitest";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { allUnits, manualFor, searchUnits, unitMeta } from "./index";
import { UNIT_FOR_PATH, manualHref, unitForPath } from "./topics";
import { HINTS, PAGE_INTRO } from "../hints/data";
import { parseMd, slug } from "../lib/markdown";
import { markFor } from "../pages/help/ManualPage";

const units = allUnits();
const titles = new Set(units.map((u) => u.title));

describe("وحدات الدليل", () => {
  it("لكل وحدة عنوان فريد، فرابط «#الوحدة» لا يلتبس", () => {
    const ids = units.map((u) => u.id);
    expect(new Set(ids).size).toBe(ids.length);
  });
  it("سطر التعليق: needs وlevel، ولا يُعرض في النص", () => {
    expect(unitMeta("### س\n<!-- needs: engines.manage|system.manage; level: advanced -->\nنص")).toEqual({ needs: ["engines.manage", "system.manage"], level: "advanced" });
    expect(unitMeta("### س\n\nنص")).toEqual({ needs: null, level: "basic" });
    expect(parseMd("### س\n<!-- level: advanced -->\nنص").map((b) => b.t)).toEqual(["h", "p"]);
  });
  it("وحدات المدير في «المساعد الذكي» تظهر لمن يدير المحركات دون إدارة المستخدمين (r6 #15)", () => {
    const tech = manualFor(new Set(["engines.manage", "engines.use"]));
    const s7 = tech.find((p) => p.key === "s7")!.units.map((u) => u.title);
    expect(s7).toContain("ما يُسمح للمساعد: اسمح / اسأل / امنع (للمدير)");
    expect(s7).toContain("وكلاء التحقق في ملفات نصية (للمدير)");
    const journalist = manualFor(new Set(["engines.use", "claims.create"]));
    expect(journalist.find((p) => p.key === "s7")!.units.map((u) => u.title)).not.toContain("وكلاء التحقق في ملفات نصية (للمدير)");
  });
  it("قاموس المصطلحات لمن يملك «إدارة النظام» أو «اعتماد حكم» ولو لم يرَ قسم الإدارة كله", () => {
    const editor = manualFor(new Set(["verdicts.approve", "claims.create"]));
    const s9 = editor.find((p) => p.key === "s9");
    expect(s9?.units.some((u) => u.title === "قاموس المصطلحات (للمحرّر والمدير)")).toBe(true);
    expect(s9?.units.some((u) => u.title === "إضافة زميل ودعوته")).toBe(false);
  });
  it("«الأساسي فقط» يخفي المتقدم، ولكل قسم وحدة أساسية على الأقل", () => {
    const all = manualFor(null);
    const basic = manualFor(null, { basicOnly: true });
    const n = (x: typeof all) => x.reduce((k, p) => k + p.units.length, 0);
    expect(n(basic)).toBeLessThan(n(all) * 0.6);
    expect(basic.every((p) => p.units.every((u) => u.level === "basic"))).toBe(true);
    expect(basic.map((p) => p.key)).toEqual(all.map((p) => p.key));
  });
  it("لا وحدات مكررة بين الأقسام (r6 #12)", () => {
    for (const t of ["دعوة الزملاء واختيار أدوارهم (للمدير فقط)", "تعديل أدوار زميل أو صلاحية واحدة (للمدير فقط)",
      "بطاقة النتيجة للنشر", "ردود جاهزة للنشر (واتساب وإكس)"]) expect(titles.has(t)).toBe(false);
    expect(units.filter((u) => u.title === "الأرقام الرسمية").length).toBe(1);
  });
});

describe("ابدأ هنا: أول يوم", () => {
  const start = (perms: string[]) => manualFor(new Set(perms)).find((p) => p.key === "start")!.units.map((u) => u.title);
  it("صفحة واحدة لكل دور، يراها صاحبها وحده", () => {
    expect(start(["claims.create", "verdicts.propose"])).toEqual(["ابدأ هنا: الصحفي"]);
    expect(start(["training.participate"])).toEqual(["ابدأ هنا: المتدرّب"]);
    expect(start(["claims.create", "verdicts.approve"])).toEqual(["ابدأ هنا: الصحفي", "ابدأ هنا: المحرّر"]);
    expect(manualFor(null).find((p) => p.key === "start")!.units.length).toBe(4);
  });
  it("كل صفحة قصيرة: صفحتا هاتف على الأكثر (نحو 250 كلمة)", () => {
    for (const u of units.filter((x) => x.key === "start")) expect(u.md.split(/\s+/).length).toBeLessThan(260);
  });
});

describe("البحث في الدليل الكامل", () => {
  it("يجد الوحدات بكلمات من نصها، دون تشكيل وبأشكال الهمزة", () => {
    const parts = manualFor(null);
    const hit = searchUnits(parts, "رمز الاعداد");
    expect(hit.has(slug("التشغيل على خادم للفريق (باختصار)"))).toBe(true);
    expect(searchUnits(parts, "عربيزي").size).toBeGreaterThan(0);
    expect(searchUnits(parts, "ك").size).toBe(0);  // حرف واحد لا يبحث
  });
  it("الإبراز يطابق الكلمة بتشكيلها وهمزتها", () => {
    expect(markFor("الاعداد")!.test("رمز الإعداد")).toBe(true);
    expect(markFor("مؤقته")!.test("نسخة مؤقتة")).toBe(true);
  });
});

describe("«؟» يفتح الوحدة المطابقة (r6 #14)", () => {
  it("كل مسار في الخريطة يشير إلى وحدة موجودة", () => {
    for (const [p, t] of UNIT_FOR_PATH) expect(titles.has(t), `${p} ← ${t}`).toBe(true);
  });
  it("كل شاشة لها تعريف صفحة لها وحدة، والأدق يغلب", () => {
    for (const [p] of PAGE_INTRO) if (!p.startsWith("/help/")) expect(unitForPath(p), p).not.toBeNull();
    expect(unitForPath("/claims/desk")).toBe("اعتماد الحكم بعينين (للمحرّر فقط)");
    expect(unitForPath("/claims/12")).toBe("بطاقة الشائعة: ما فيها");
    expect(unitForPath("/media-lab")).toBe("الصور والفيديو: رفع ملف وقراءة النتيجة");
    expect(manualHref("سجل العمليات")).toBe("/help/manual#m-سجل-العمليات");
  });
  it("/help/manual له تعريفه لا تعريف «الدليل» المختصر", () => {
    const intro = PAGE_INTRO.find(([p]) => "/help/manual".startsWith(p))!;
    expect(intro[0]).toBe("/help/manual");
  });
});

describe("التلميحات (r6 #18)", () => {
  // نص كل ملفات الواجهة: مفتاح التلميح نص عنصر ظاهر، فإن لم يوجد في أي ملف فلن يظهر التلميح أبدًا
  const read = (d: string): string => readdirSync(d, { withFileTypes: true }).map((e) => {
    const f = join(d, e.name);
    if (e.isDirectory()) return e.name === "manual" ? "" : read(f);
    return /\.(tsx?|ts)$/.test(e.name) && !/\.test\.tsx?$/.test(e.name) && !f.endsWith(join("hints", "data.ts")) ? readFileSync(f, "utf8") : "";
  }).join("\n");
  const ui = read(join(__dirname, ".."));
  // مجموعات «الإدارة» الجديدة (E5) قد تصل من فريق آخر بعد هذا الاختبار؛ تُزال من هنا حين تُبنى
  const PENDING = new Set(["الأمان والخصوصية"]);
  it("كل مفتاح في HINTS نص موجود في الواجهة", () => {
    const stale = Object.keys(HINTS).filter((k) => !PENDING.has(k) && !ui.includes(k));
    expect(stale).toEqual([]);
  });
});
