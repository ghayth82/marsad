// مطابقة نص عربي كما يكتبه الناس: دون همزات وتشكيل، و«المدارس» تجد «للمدارس» و«بالمدارس» (نظير marsad.text في الخادم).
const DIAC = /[ؐ-ًؚ-ٰٟۖ-ۭـ]/g;
const MAP: Record<string, string> = { "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي" };

export function normAr(s: string): string {
  return (s || "").normalize("NFKC").replace(DIAC, "").replace(/[أإآٱىةؤئ]/g, (c) => MAP[c] ?? c)
    .replace(/[٠-٩]/g, (d) => String("٠١٢٣٤٥٦٧٨٩".indexOf(d))).toLowerCase().replace(/[^\p{L}\p{N}\s]/gu, " ").replace(/\s+/g, " ").trim();
}

const LONG = ["وبال", "وكال", "ولل", "وال", "بال", "فال", "كال", "لل", "ال"];
const ONE = ["و", "ب", "ل", "ف", "ك"];

/** يحذف سابقة ملتصقة واحدة إن بقي بعدها ما يكفي لكلمة («وزير» تبقى كما هي). */
export function stripPrefix(w: string): string {
  for (const p of LONG) if (w.startsWith(p) && w.length - p.length >= 2) return w.slice(p.length);
  for (const p of ONE) if (w.startsWith(p) && w.length - 1 >= 4) return w.slice(1);
  return w;
}

export const searchTerms = (q: string) => normAr(q).split(" ").filter(Boolean).map(stripPrefix);

/** هل يحوي النص كل كلمات البحث (بأي سابقة)؟ */
export function matchAr(hay: string, q: string): boolean {
  const h = normAr(hay);
  return searchTerms(q).every((t) => h.includes(t));
}
