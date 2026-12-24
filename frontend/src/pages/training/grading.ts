// منطق صغير مشترك بين شاشات الصفوف: معايير التصحيح، حالة الطالب في الواجب، ورمز الانضمام.

export type Criterion = { key?: string; name: string; max: number; auto: "verdict" | "evidence" | "steps" | null };
export type Result = { status: "graded" | "regrade" | "pending" | "partial" | "missing" | "zero"; percent: number | null; late: boolean;
  answered: number; total: number; unsubmitted?: boolean };

export const DEFAULT_RUBRIC: Criterion[] = [
  { key: "verdict", name: "صحة الحكم", max: 40, auto: "verdict" },
  { key: "evidence", name: "درجة الدليل", max: 20, auto: "evidence" },
  { key: "reasoning", name: "التعليل", max: 40, auto: null },
];

export const AUTO_AR: Record<string, string> = { verdict: "آلي: يطابق الحكم (ونصفه للحكم المجاور)", evidence: "آلي: يطابق درجة الدليل",
  steps: "آلي: خطوات «حقق بنفسك»" };

export const STATUS_AR: Record<Result["status"], string> = {
  graded: "مصحّح", regrade: "يُعاد التصحيح", pending: "بانتظار التصحيح", partial: "سلّم بعضه", missing: "لم يسلّم", zero: "لم يُسلَّم",
};

export function rubricTotal(r: Criterion[]): number {
  return r.reduce((s, c) => s + (Number(c.max) || 0), 0);
}

/** رسالة الخطأ الأولى في المعايير قبل الإرسال، أو "" إن كانت سليمة. */
export function rubricError(r: Criterion[]): string {
  if (!r.length) return "أضف معيارًا واحدًا على الأقل";
  if (r.length > 8) return "ثمانية معايير على الأكثر";
  for (const [i, c] of r.entries()) {
    if (!c.name.trim()) return `اكتب اسم المعيار ${i + 1}`;
    if (!(Number(c.max) > 0 && Number(c.max) <= 100)) return `الدرجة القصوى للمعيار «${c.name}» بين 1 و100`;
  }
  const autos = r.map((c) => c.auto).filter(Boolean);
  if (new Set(autos).size !== autos.length) return "كل معيار آلي يُذكر مرة واحدة";
  return "";
}

export function resultText(r: Result | null | undefined): string {
  if (!r) return "";
  let base = r.percent != null ? `${r.percent} / 100` : STATUS_AR[r.status];
  if (r.status === "regrade") base += " · يُعاد التصحيح";
  else if (r.status === "zero" || r.unsubmitted) base += " · لم يُسلَّم";
  return r.late ? `${base} · متأخر` : base;
}

export function resultPill(r: Result | null | undefined): string {
  if (!r || r.status === "missing" || r.status === "zero") return "p-bad";
  if (r.status !== "graded") return "p-warn";
  return (r.percent ?? 0) >= 75 ? "p-ok" : (r.percent ?? 0) >= 50 ? "p-warn" : "p-bad";
}

/** الرمز كما يكتبه الطالب: أحرف صغيرة أو مسافات أو شرطة تُقبل. */
export function normalizeCode(s: string): string {
  return s.toUpperCase().replace(/[^A-Z0-9]/g, "");
}

/** yyyy-mm-dd + hh:mm بالتوقيت المحلي ← ISO (للموعد)، أو null إن كان فارغًا. */
export function dueIso(day: string, time: string): string | null {
  if (!day) return null;
  const d = new Date(`${day}T${time || "23:59"}:00`);
  return Number.isNaN(d.getTime()) ? null : d.toISOString();
}

/** ISO ← [yyyy-mm-dd، hh:mm] بالتوقيت المحلي لحقول التعديل. */
export function splitDue(iso: string | null): [string, string] {
  if (!iso) return ["", ""];
  const d = new Date(iso);
  const p = (n: number) => String(n).padStart(2, "0");
  return [`${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`, `${p(d.getHours())}:${p(d.getMinutes())}`];
}
