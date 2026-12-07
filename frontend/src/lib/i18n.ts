// العدد والمعدود بالعربية، والتواريخ يوم/شهر/سنة بتوقيت الجهاز.
// القاعدة: 1 «مصدر واحد»، 2 «مصدران»، 3–10 «3 مصادر»، 11–99 «11 مصدرًا»، 100 «100 مصدر»، 103 «103 مصادر»، 111 «111 مصدرًا».

export type Forms = {
  /** المفرد المجرد: «مصدر» */
  one: string;
  /** المثنى: «مصدران» */
  two: string;
  /** الجمع (3–10): «مصادر» */
  few: string;
  /** المفرد المنصوب (11–99): «مصدرًا» */
  many: string;
  /** المؤنث: «مادة واحدة» بدل «واحد» */
  fem?: boolean;
  /** نص الصفر إن أردته مختلفًا: «لا مصادر» */
  zero?: string;
};

const num = (n: number) => n.toLocaleString("en-US");

/** العدد مع معدوده بصيغته الصحيحة. */
export function countAr(n: number, f: Forms): string {
  if (!Number.isFinite(n)) return "";
  const a = Math.abs(Math.trunc(n));
  if (a === 0) return f.zero ?? `0 ${f.few}`;
  if (a === 1) return `${f.one} ${f.fem ? "واحدة" : "واحد"}`;
  if (a === 2) return f.two;
  const r = a % 100;
  if (a >= 3 && a <= 10) return `${num(n)} ${f.few}`;
  if (a < 100) return `${num(n)} ${f.many}`;
  // مئة فأكثر: المعدود بحسب آخر رقمين
  if (r === 0 || r === 1 || r === 2) return `${num(n)} ${f.one}`;
  if (r <= 10) return `${num(n)} ${f.few}`;
  return `${num(n)} ${f.many}`;
}

/** صيغ جاهزة لأكثر ما يُعدّ في البرنامج. */
export const W = {
  item: { one: "مادة", two: "مادتان", few: "مواد", many: "مادة", fem: true },
  news: { one: "خبر", two: "خبران", few: "أخبار", many: "خبرًا" },
  source: { one: "مصدر", two: "مصدران", few: "مصادر", many: "مصدرًا" },
  result: { one: "نتيجة", two: "نتيجتان", few: "نتائج", many: "نتيجة", fem: true },
  alert: { one: "تنبيه", two: "تنبيهان", few: "تنبيهات", many: "تنبيهًا" },
  day: { one: "يوم", two: "يومان", few: "أيام", many: "يومًا" },
  claim: { one: "ادّعاء", two: "ادّعاءان", few: "ادّعاءات", many: "ادّعاءً" },
  file: { one: "ملف", two: "ملفان", few: "ملفات", many: "ملفًا" },
} satisfies Record<string, Forms>;

const pad = (x: number) => String(x).padStart(2, "0");

/** «8/12/2026» بتوقيت الجهاز. فارغ أو غير صالح: «—». */
export function fmtDateAr(iso: string | Date | null | undefined): string {
  if (!iso) return "—";
  const d = iso instanceof Date ? iso : new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return `${d.getDate()}/${d.getMonth() + 1}/${d.getFullYear()}`;
}

/** «8/12/2026، 3:05 م» بتوقيت الجهاز. */
export function fmtDateTimeAr(iso: string | Date | null | undefined): string {
  if (!iso) return "—";
  const d = iso instanceof Date ? iso : new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  const h = d.getHours();
  const h12 = h % 12 || 12;
  return `${fmtDateAr(d)}، ${h12}:${pad(d.getMinutes())} ${h < 12 ? "ص" : "م"}`;
}

/** بداية اليوم بتوقيت الجهاز، مزاحًا بعدد أيام (0 اليوم، 1 أمس). */
export function dayStart(daysAgo = 0, now = new Date()): Date {
  const d = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  d.setDate(d.getDate() - daysAgo);
  return d;
}
