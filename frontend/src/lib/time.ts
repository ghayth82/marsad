// عرض الأوقات. وقت النشر يُعرض بتوقيت بلد الموقع مع اسمه («24/11/2026، 9:45 م بتوقيت مصر»)، ومعه وقت جهازك حين يختلف.
// وقت النشر قد يكون تاريخًا دون ساعة (خرائط بعض المواقع)، فلا نخترع له ساعة.
// الترتيب يوم/شهر/سنة دائمًا (lib/i18n)، لا ما يختاره المتصفح.
import { fmtDateAr, fmtDateTimeAr, fmtTimeAr } from "./i18n";

export const fmtTime = (iso: string | null | undefined) => fmtDateTimeAr(iso);

export type PubTz = { published_tz?: string; published_tz_label?: string; published_tz_assumed?: boolean };

/** «24/11/2026، 9:45 م بتوقيت مصر (10:45 م بتوقيت جهازك)». compact: دون التوضيح الزائد في القوائم. */
export function fmtPublished(iso: string | null | undefined, dateOnly?: boolean, tz?: PubTz, compact?: boolean): string {
  if (!iso) return "—";
  // التاريخ دون ساعة محفوظ عند منتصف الليل بتوقيت غرينتش؛ نعرض اليوم نفسه دون تحويله لتوقيت آخر
  if (dateOnly) return `${fmtDateAr(iso, "UTC")} (الساعة غير معلنة)`;
  if (!tz?.published_tz) return fmtTime(iso);
  const there = fmtDateTimeAr(iso, tz.published_tz);
  const label = `بتوقيت ${tz.published_tz_label ?? ""}`.trim();
  const mineTz = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const differs = fmtTimeAr(iso, tz.published_tz) !== fmtTimeAr(iso, mineTz);
  const assumed = tz.published_tz_assumed && !compact ? " (بلد الموقع غير مسجّل؛ يُفترض توقيت عمّان)" : "";
  return `${there} ${label}${assumed}${differs ? ` (${fmtTimeAr(iso)} بتوقيت جهازك)` : ""}`;
}

/** وقت النشر في سطر واحد بلا أقواس متداخلة: النص الرئيسي، وملاحظات تُجمع في تلميح ⓘ واحد
 * (وقت جهازك حين يختلف، وبلد الموقع غير المسجّل). */
export function publishedParts(iso: string | null | undefined, dateOnly?: boolean, tz?: PubTz): { main: string; notes: string[] } {
  if (!iso) return { main: "—", notes: [] };
  if (dateOnly) return { main: fmtDateAr(iso, "UTC"), notes: ["الساعة غير معلنة"] };
  if (!tz?.published_tz) return { main: fmtTime(iso), notes: [] };
  const notes: string[] = [];
  const mineTz = Intl.DateTimeFormat().resolvedOptions().timeZone;
  if (fmtTimeAr(iso, tz.published_tz) !== fmtTimeAr(iso, mineTz)) notes.push(`${fmtTimeAr(iso)} بتوقيت جهازك`);
  if (tz.published_tz_assumed) notes.push("بلد الموقع غير مسجّل؛ يُفترض توقيت عمّان");
  return { main: `${fmtDateTimeAr(iso, tz.published_tz)} ${`بتوقيت ${tz.published_tz_label ?? ""}`.trim()}`, notes };
}
