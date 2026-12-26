// دليل التدريب الكامل: نص Markdown مضمّن في الواجهة (يعمل دون شبكة)، مقسوم إلى أقسام لكل منها الصلاحيات التي تحتاجها.
// كل قسم وحدات («### عنوان»). الوحدة تُخصَّص بسطر تعليق تحت عنوانها مباشرة:
//   <!-- needs: engines.manage|system.manage; level: advanced -->
// needs: يراها من يملك أيًا من هذه الصلاحيات (حتى لو لم يرَ القسم كله). دونها تُفهم من علامة العنوان «(للمدير…)» و«(للمحرّر…)»…
// level: advanced = «متقدم» (تُخفى في «الأساسي فقط»). دونه = «أساسي».
import { slug } from "../lib/markdown";
import s0 from "./s0.md?raw";
import start from "./start.md?raw";
import s1 from "./s1.md?raw";
import s2 from "./s2.md?raw";
import s3 from "./s3.md?raw";
import s4 from "./s4.md?raw";
import s5 from "./s5.md?raw";
import s6 from "./s6.md?raw";
import s7 from "./s7.md?raw";
import s8 from "./s8.md?raw";
import s9 from "./s9.md?raw";
import s10 from "./s10.md?raw";
import s11 from "./s11.md?raw";

const ADMIN = ["users.manage", "system.manage"];
const CLAIMS = ["claims.create", "verdicts.propose", "verdicts.approve"];
export const MANUAL: { key: string; md: string; any: string[] }[] = [
  { key: "s0", md: s0, any: [] },
  { key: "start", md: start, any: [] },
  { key: "s1", md: s1, any: [] },
  { key: "s2", md: s2, any: ["monitor.view", "sources.view"] },
  { key: "s3", md: s3, any: CLAIMS },
  { key: "s4", md: s4, any: ["labs.use", ...CLAIMS] },
  { key: "s5", md: s5, any: ["cases.create", "stories.write", "stories.approve", "contacts.use", "foi.use"] },
  { key: "s6", md: s6, any: ["monitor.view", "stats.view", "ratings.view", "verdicts.approve"] },
  { key: "s7", md: s7, any: ["engines.use", "engines.manage"] },
  { key: "s8", md: s8, any: ["training.participate", "training.manage", "classes.teach"] },
  { key: "s9", md: s9, any: ADMIN },
  { key: "s10", md: s10, any: [] },
  { key: "s11", md: s11, any: [] },
];

/** الصلاحيات التي يحتاجها قسم فرعي من علامته في عنوانه. لا علامة = للجميع ممن يرى القسم. */
export function headingNeeds(title: string): string[] {
  const m = title.match(/\((ل[^)]*)\)\s*$/);
  if (!m) return [];
  const t = m[1];
  const need: string[] = [];
  if (/مدير/.test(t)) need.push(...ADMIN);
  if (/محرّر|محرر/.test(t)) need.push("verdicts.approve", "sources.manage");
  if (/مدرّس|مدرس/.test(t)) need.push("training.manage", "classes.teach");
  if (/طالب|متدرّب/.test(t)) need.push("training.participate");
  return need;
}

export type Level = "basic" | "advanced";
export type ManualUnit = { title: string; id: string; md: string; level: Level; needs: string[] | null };
export type ManualPart = { key: string; title: string; id: string; md: string; head: string; units: ManualUnit[] };

const META = /^<!--\s*(.*?)\s*-->\s*$/;

/** سطر التعليق تحت العنوان: needs وlevel. */
export function unitMeta(md: string): { needs: string[] | null; level: Level } {
  const line = md.split("\n").slice(1).find((l) => l.trim()) ?? "";
  const m = line.trim().match(META);
  let needs: string[] | null = null;
  let level: Level = "basic";
  if (m) for (const part of m[1].split(";")) {
    const [k, v = ""] = part.split(":").map((x) => x.trim());
    if (k === "needs") needs = v.split("|").map((x) => x.trim()).filter(Boolean);
    if (k === "level" && v === "advanced") level = "advanced";
  }
  return { needs, level };
}

/** قسم Markdown ← مقدمته (العنوان «##» وما قبل أول وحدة) ووحداته. */
export function unitsOf(md: string): { head: string; units: ManualUnit[] } {
  const parts = md.split(/\n(?=### )/);
  const head = parts[0].startsWith("### ") ? "" : parts.shift()!;
  return {
    head,
    units: parts.map((p) => {
      const title = p.split("\n")[0].replace(/^###\s+/, "").trim();
      return { title, id: slug(title), md: p, ...unitMeta(p) };
    }),
  };
}

export type ManualOpts = { basicOnly?: boolean };

/** الأقسام كما يراها من يملك هذه الصلاحيات (null = الدليل كاملًا). الوحدات المقيّدة تُحذف لغير أصحابها،
 * والوحدة التي لها needs صريحة تظهر لأصحابها ولو لم يروا القسم كله (مثل وحدات المدير في «المساعد الذكي» لمن يدير المحركات). */
export function manualFor(perms: Set<string> | null, opts: ManualOpts = {}): ManualPart[] {
  const ok = (any: string[]) => perms === null || !any.length || any.some((p) => perms.has(p));
  const out: ManualPart[] = [];
  for (const s of MANUAL) {
    const sectionOk = ok(s.any);
    const { head, units } = unitsOf(s.md);
    const kept = units.filter((u) => {
      if (opts.basicOnly && u.level === "advanced") return false;
      if (u.needs) return ok(u.needs);
      return sectionOk && ok(headingNeeds(u.title));
    });
    if (!sectionOk && !kept.length) continue;
    if (sectionOk && !kept.length && units.length) continue;  // «الأساسي فقط» لم يُبقِ من القسم شيئًا
    const md = [head, ...kept.map((u) => u.md)].filter(Boolean).join("\n");
    const title = (head.match(/^##\s+(.*)$/m)?.[1] ?? s.key).trim();
    out.push({ key: s.key, title, id: "m-sec-" + s.key, md, head, units: kept });
  }
  return out;
}

/** كل الوحدات بعناوينها (للاختبارات والبحث). */
export function allUnits(): (ManualUnit & { key: string })[] {
  return MANUAL.flatMap((s) => unitsOf(s.md).units.map((u) => ({ ...u, key: s.key })));
}

/** يطابق كلمات البحث في عنوان الوحدة ونصها (دون تشكيل، وبأشكال الهمزة والتاء المربوطة). */
export function normSearch(t: string): string {
  return t.replace(/[\u064B-\u0652\u0640]/g, "").replace(/[أإآ]/g, "ا").replace(/ة/g, "ه").replace(/ى/g, "ي").replace(/[«»"'`*]/g, "").toLowerCase();
}

export function searchUnits(parts: ManualPart[], q: string): Set<string> {
  const words = normSearch(q).split(/\s+/).filter((w) => w.length > 1);
  const hit = new Set<string>();
  if (!words.length) return hit;
  for (const p of parts) for (const u of p.units) {
    const t = normSearch(u.md);
    if (words.every((w) => t.includes(w))) hit.add(u.id);
  }
  return hit;
}
