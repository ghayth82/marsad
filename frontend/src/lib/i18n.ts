// العدد والمعدود بالعربية، والتواريخ يوم/شهر/سنة بتوقيت الجهاز.
// القاعدة: 0 «لا مصادر»، 1 «مصدر واحد»، 2 «مصدران»، 3–10 «3 مصادر»، 11–99 «11 مصدرًا»، 100 «100 مصدر»، 103 «103 مصادر»، 111 «111 مصدرًا».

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
  if (a === 0) return f.zero ?? `لا ${f.few}`;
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
  item: { one: "خبر", two: "خبران", few: "أخبار", many: "خبرًا" },  // ما يُرصد: «خبر» في لغة الصحفي لا «مادة»
  news: { one: "خبر", two: "خبران", few: "أخبار", many: "خبرًا" },
  source: { one: "مصدر", two: "مصدران", few: "مصادر", many: "مصدرًا" },
  result: { one: "نتيجة", two: "نتيجتان", few: "نتائج", many: "نتيجة", fem: true },
  alert: { one: "تنبيه", two: "تنبيهان", few: "تنبيهات", many: "تنبيهًا" },
  day: { one: "يوم", two: "يومان", few: "أيام", many: "يومًا" },
  // «الشائعة» اسم ما يُسجَّل للتحقق في كل الشاشات (قرار 24 ديسمبر)؛ المفتاح claim كما هو
  claim: { one: "شائعة", two: "شائعتان", few: "شائعات", many: "شائعة", fem: true },
  file: { one: "ملف", two: "ملفان", few: "ملفات", many: "ملفًا" },
  verdict: { one: "حكم", two: "حكمان", few: "أحكام", many: "حكمًا" },
  post: { one: "منشور", two: "منشوران", few: "منشورات", many: "منشورًا" },
  row: { one: "صف", two: "صفان", few: "صفوف", many: "صفًا" },
  hour: { one: "ساعة", two: "ساعتان", few: "ساعات", many: "ساعة", fem: true },
  minute: { one: "دقيقة", two: "دقيقتان", few: "دقائق", many: "دقيقة", fem: true },
  appearance: { one: "ظهور", two: "ظهوران", few: "ظهورات", many: "ظهورًا" },
  time: { one: "مرة", two: "مرتان", few: "مرات", many: "مرة", fem: true },
  link: { one: "رابط", two: "رابطان", few: "روابط", many: "رابطًا" },
  story: { one: "قصة", two: "قصتان", few: "قصص", many: "قصة", fem: true },
  evidence: { one: "دليل", two: "دليلان", few: "أدلة", many: "دليلًا" },
  user: { one: "مستخدم", two: "مستخدمان", few: "مستخدمين", many: "مستخدمًا" },
} satisfies Record<string, Forms>;

/** المدة بعد «قبل» (مجرورة): «قبل دقيقة»، «قبل ساعتين»، «قبل 5 أيام»، «قبل 12 دقيقة». */
export function agoCount(n: number, f: Forms): string {
  const a = Math.abs(Math.trunc(n));
  if (a === 1) return f.one;
  if (a === 2) return f.two.replace(/ان$/, "ين");
  return countAr(n, f);
}

/** «الآن»، «قبل 12 دقيقة»، «قبل ساعتين»، «قبل 5 أيام» من تاريخ مضى. */
export function agoAr(iso: string | Date | null | undefined, now = Date.now()): string {
  if (!iso) return "—";
  const t = iso instanceof Date ? iso.getTime() : Date.parse(iso);
  if (Number.isNaN(t)) return "—";
  const m = Math.round((now - t) / 60000);
  if (m < 1) return "الآن";
  if (m < 60) return `قبل ${agoCount(m, W.minute)}`;
  if (m < 1440) return `قبل ${agoCount(Math.round(m / 60), W.hour)}`;
  return `قبل ${agoCount(Math.round(m / 1440), W.day)}`;
}

/** حجم الملف بأسلوب واحد في كل الشاشات: «8 كيلوبايت»، «35 ميغابايت»، «1.2 غيغابايت». */
export function sizeAr(bytes: number | null | undefined): string {
  const n = Math.max(0, Number(bytes) || 0);
  if (n === 0) return "لا شيء";  // لا «1 كيلوبايت» حين لم يُستعمل شيء (r1 #16)
  const trim = (x: number) => x.toFixed(1).replace(/\.0$/, "");
  if (n < 1024 * 1024) return `${Math.max(1, Math.round(n / 1024))} كيلوبايت`;
  if (n < 1024 ** 3) { const mb = n / 1024 / 1024; return `${mb < 10 ? trim(mb) : Math.round(mb)} ميغابايت`; }
  return `${trim(n / 1024 ** 3)} غيغابايت`;
}

/** مدة بكلمات، دون كسور: «أقل من دقيقة»، «6 دقائق»، «3 ساعات»، «يومان». */
export function durationAr(hours: number | null | undefined): string {
  if (hours == null || !Number.isFinite(hours)) return "—";
  const mins = hours * 60;
  if (mins < 1) return "أقل من دقيقة";
  if (mins < 59.5) return countAr(Math.round(mins), W.minute);
  if (hours < 47.5) return countAr(Math.round(hours), W.hour);
  return countAr(Math.round(hours / 24), W.day);
}

const TZ_AR: Record<string, string> = {
  "Asia/Amman": "عمّان", "Asia/Riyadh": "الرياض", "Asia/Dubai": "دبي", "Asia/Qatar": "الدوحة", "Asia/Kuwait": "الكويت",
  "Asia/Bahrain": "المنامة", "Asia/Muscat": "مسقط", "Asia/Baghdad": "بغداد", "Asia/Damascus": "دمشق", "Asia/Beirut": "بيروت",
  "Asia/Jerusalem": "القدس", "Asia/Gaza": "غزة", "Asia/Hebron": "الخليل", "Asia/Aden": "عدن", "Africa/Cairo": "القاهرة",
  "Africa/Khartoum": "الخرطوم", "Africa/Tripoli": "طرابلس", "Africa/Tunis": "تونس", "Africa/Algiers": "الجزائر",
  "Africa/Casablanca": "الدار البيضاء", "Europe/Istanbul": "إسطنبول", "Europe/London": "لندن", "UTC": "غرينتش", "Etc/UTC": "غرينتش",
};

/** «Asia/Amman» ← «عمّان»؛ غير المعروف يبقى باسمه. */
export const tzAr = (zone: string | null | undefined) => (zone ? TZ_AR[zone] ?? zone : "");

const pad = (x: number) => String(x).padStart(2, "0");

type Parts = { y: number; m: number; d: number; h: number; min: number };

/** مكوّنات الوقت بتوقيت الجهاز، أو بمنطقة زمنية محددة (مثل توقيت بلد الموقع). */
function parts(d: Date, tz?: string): Parts {
  if (!tz) return { y: d.getFullYear(), m: d.getMonth() + 1, d: d.getDate(), h: d.getHours(), min: d.getMinutes() };
  try {
    const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", { timeZone: tz, year: "numeric", month: "numeric", day: "numeric",
      hour: "numeric", minute: "numeric", hourCycle: "h23" }).formatToParts(d).map((x) => [x.type, x.value]));
    return { y: +p.year, m: +p.month, d: +p.day, h: +p.hour % 24, min: +p.minute };
  } catch {
    return parts(d);
  }
}

const toDate = (iso: string | Date | null | undefined) => {
  if (!iso) return null;
  const d = iso instanceof Date ? iso : new Date(iso);
  return Number.isNaN(d.getTime()) ? null : d;
};

/** «8/12/2026» بتوقيت الجهاز (أو بمنطقة tz). فارغ أو غير صالح: «—». */
export function fmtDateAr(iso: string | Date | null | undefined, tz?: string): string {
  const d = toDate(iso);
  if (!d) return "—";
  const p = parts(d, tz);
  return `${p.d}/${p.m}/${p.y}`;
}

/** «3:05 م» بتوقيت الجهاز (أو بمنطقة tz). */
export function fmtTimeAr(iso: string | Date | null | undefined, tz?: string): string {
  const d = toDate(iso);
  if (!d) return "—";
  const p = parts(d, tz);
  return `${p.h % 12 || 12}:${pad(p.min)} ${p.h < 12 ? "ص" : "م"}`;
}

/** «8/12/2026، 3:05 م» بتوقيت الجهاز (أو بمنطقة tz): الترتيب نفسه في كل الشاشات. */
export function fmtDateTimeAr(iso: string | Date | null | undefined, tz?: string): string {
  const d = toDate(iso);
  if (!d) return "—";
  return `${fmtDateAr(d, tz)}، ${fmtTimeAr(d, tz)}`;
}

/** بداية اليوم بتوقيت الجهاز، مزاحًا بعدد أيام (0 اليوم، 1 أمس). */
export function dayStart(daysAgo = 0, now = new Date()): Date {
  const d = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  d.setDate(d.getDate() - daysAgo);
  return d;
}
