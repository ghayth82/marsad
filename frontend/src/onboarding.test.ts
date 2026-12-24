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

import { asOfAr, asOfIso } from "./pages/tools/Tools";
describe("تاريخ الرقم الرسمي يوم/شهر/سنة", () => {
  it("يُكتب كما في بقية البرنامج ويُرسل بصيغة الخادم", () => {
    expect(asOfIso("30/9/2026")).toBe("2026-09-30");
    expect(asOfIso("9/2026")).toBe("2026-09");
    expect(asOfIso("2026")).toBe("2026");
    expect(asOfAr("2026-09-30")).toBe("30/9/2026");
    expect(asOfAr("2026-09")).toBe("9/2026");
  });
});

import { manualFor, headingNeeds } from "./manual";
import { parseMd } from "./lib/markdown";
import { mergedSections, sectionsFor } from "./pages/Help";
import { parseEmails } from "./pages/training/ClassTools";
import { goalTarget } from "./components/GetStarted";
import { approvalNote } from "./pages/capabilities/Mission";
import { bigModeChanges } from "./components/AppBanners";
import { TASKS, tasksFor } from "./pages/help/tasks";

describe("دليل التدريب حسب الدور", () => {
  it("المتدرّب لا يرى الإدارة ولا أقسام المدير الفرعية", () => {
    const t = manualFor(new Set(["training.participate"]));
    const keys = t.map((p) => p.key);
    expect(keys).toContain("s8");
    expect(keys).not.toContain("s9");
    const s1 = t.find((p) => p.key === "s1")!.md;
    expect(s1).not.toContain("(للمدير فقط)");
    expect(manualFor(null).length).toBe(12);
    expect(headingNeeds("إنشاء صف (للمدرّس)")).toContain("training.manage");
    expect(headingNeeds("التمارين")).toEqual([]);
  });
  it("عارض Markdown: عناوين وقوائم وجداول دون HTML خام", () => {
    const b = parseMd("## عنوان\n\n1. أولى\n2. ثانية\n\n| أ | ب |\n|---|---|\n| 1 | 2 |\n\n<script>x</script>");
    expect(b.map((x) => x.t)).toEqual(["h", "ol", "table", "p"]);
    expect((b[3] as { text: string }).text).toBe("<script>x</script>");  // نص يُعرض كما هو، لا يُنفَّذ
  });
  it("الدليل المختصر: الأقسام المكررة مدموجة، وأقسام المدير للمدير وحده", () => {
    const ids = mergedSections().map((x) => x.id);
    expect(ids).not.toContain("tool-transcripts");
    expect(ids).not.toContain("org");
    const trainee = sectionsFor((p) => p === "/training" || p === "/me" || p === "/help", (p) => p === "training.participate").map((x) => x.id);
    expect(trainee).not.toContain("privacy-admin");
    expect(trainee).not.toContain("security");
    expect(trainee).toContain("training");
  });
  it("المهام تُصفّى بالصلاحيات", () => {
    const t = tasksFor((p) => p === "training.participate").map((x) => x.id);
    expect(t).toEqual(["first-check"]);
    expect(new Set(TASKS.map((x) => x.id)).size).toBe(TASKS.length);
  });
});

describe("الصفوف والرئيسية والمهمة", () => {
  it("قائمة البريد من نص ملصوق أو CSV، دون تكرار", () => {
    const r = parseEmails("البريد,الاسم\nsara@example.com, سارة\nali@example.com\nSARA@example.com\nnot-an-email");
    expect(r.map((x) => x.email)).toEqual(["sara@example.com", "ali@example.com"]);
    expect(r[0].name).toBe("سارة");
  });
  it("بطاقات الرئيسية تفتح «وضع المهمة» لمن يتعلّم الخطوات", () => {
    expect(goalTarget({ to: "/rumors", mission: "whatsapp" }, true, true)).toBe("/mission?job=whatsapp");
    expect(goalTarget({ to: "/rumors", mission: "whatsapp" }, false, true)).toBe("/rumors");
    expect(goalTarget({ to: "/live" }, true, true)).toBe("/live");
  });
  it("نص الاعتماد يتبع قاعدة الجهة", () => {
    expect(approvalNote({ four_eyes: true, approvers: 3 })).toContain("غير كاتبه");
    expect(approvalNote({ four_eyes: false, approvers: 1 })).toContain("اعتماد ذاتي");
  });
  it("«واجهة كبيرة وبسيطة» بعلامة واحدة", () => {
    expect(bigModeChanges(true)).toEqual({ font_scale: 1.3, appearance: { big: true, easy: true, contrast: true } });
    expect(bigModeChanges(false).font_scale).toBe(1);
  });
});
