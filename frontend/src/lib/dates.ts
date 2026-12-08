// تاريخ يكتبه المستخدم يومًا/شهرًا/سنة ← yyyy-mm-dd، والعكس للعرض. تُقبل الأرقام العربية والفواصل / - . والصيغة yyyy-mm-dd.

const AR = "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹";
const latin = (s: string) => s.replace(/[٠-٩۰-۹]/g, (c) => String(AR.indexOf(c) % 10));
const pad = (n: number) => String(n).padStart(2, "0");

function valid(y: number, m: number, d: number): boolean {
  if (!(y >= 1900 && y <= 2100 && m >= 1 && m <= 12 && d >= 1)) return false;
  return d <= new Date(Date.UTC(y, m, 0)).getUTCDate();
}

/** «15/12/2026» أو «١٥-١٢-٢٠٢٦» أو «2026-12-15» ← «2026-12-15»؛ غير الصحيح ← "". */
export function parseDateAr(text: string): string {
  const t = latin(String(text ?? "")).trim();
  let m = t.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
  if (m) {
    const [y, mo, d] = [+m[1], +m[2], +m[3]];
    return valid(y, mo, d) ? `${y}-${pad(mo)}-${pad(d)}` : "";
  }
  m = t.match(/^(\d{1,2})\s*[/.\-\\]\s*(\d{1,2})\s*[/.\-\\]\s*(\d{2}|\d{4})$/);
  if (!m) return "";
  const d = +m[1], mo = +m[2];
  const y = m[3].length === 2 ? 2000 + +m[3] : +m[3];
  return valid(y, mo, d) ? `${y}-${pad(mo)}-${pad(d)}` : "";
}

/** «2026-12-05» ← «5/12/2026». */
export function toDmy(iso: string): string {
  const m = String(iso ?? "").match(/^(\d{4})-(\d{2})-(\d{2})/);
  return m ? `${+m[3]}/${+m[2]}/${m[1]}` : "";
}
