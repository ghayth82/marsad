// دليل التدريب الكامل: نص Markdown مضمّن في الواجهة (يعمل دون شبكة)، مقسوم إلى أقسام لكل منها الصلاحيات التي تحتاجها،
// والأقسام الفرعية المعلّمة «(للمدير…)» أو «(للمحرّر…)» أو «(للمدرّس)» تظهر لمن يملك صلاحيتها وحده.
import s0 from "./s0.md?raw";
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

export type ManualPart = { key: string; title: string; id: string; md: string };

/** الأقسام كما يراها من يملك هذه الصلاحيات (null = الدليل كاملًا). الأقسام الفرعية المقيّدة تُحذف لغير أصحابها. */
export function manualFor(perms: Set<string> | null): ManualPart[] {
  const ok = (any: string[]) => perms === null || !any.length || any.some((p) => perms.has(p));
  return MANUAL.filter((s) => ok(s.any)).map((s) => {
    const parts = s.md.split(/\n(?=### )/);
    const kept = parts.filter((p, i) => i === 0 || ok(headingNeeds(p.split("\n")[0].replace(/^###\s+/, ""))));
    const md = kept.join("\n");
    const title = (md.match(/^##\s+(.*)$/m)?.[1] ?? s.key).trim();
    return { key: s.key, title, id: "m-sec-" + s.key, md };
  });
}
