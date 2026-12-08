// أدوات التحقق البصري: روابط البحث العكسي، وتحليل روابط الخرائط، واتجاهات البوصلة.
// (مطابقة لـ backend/marsad/labs/reverse.py وplace_time.parse_location.)

export type Engine = { key: string; name: string; byUrl: (u: string) => string; upload: string; howto: string };

export const ENGINES: Engine[] = [
  { key: "google", name: "Google Lens", byUrl: (u) => `https://lens.google.com/uploadbyurl?url=${u}`, upload: "https://images.google.com/",
    howto: "اضغط أيقونة الكاميرا (البحث بالصورة)، ثم الصق الصورة أو اسحبها إلى المربع." },
  { key: "yandex", name: "Yandex", byUrl: (u) => `https://yandex.com/images/search?rpt=imageview&url=${u}`, upload: "https://yandex.com/images/",
    howto: "اضغط أيقونة الكاميرا بجانب مربع البحث، ثم اسحب الصورة أو الصقها أو اخترها من جهازك." },
  { key: "tineye", name: "TinEye", byUrl: (u) => `https://tineye.com/search?url=${u}`, upload: "https://tineye.com/",
    howto: "اسحب الصورة إلى الصفحة أو الصقها (Ctrl+V)، أو اضغط زر الرفع واخترها." },
  { key: "bing", name: "Bing", byUrl: (u) => `https://www.bing.com/images/search?view=detailv2&iss=sbi&q=imgurl:${u}`, upload: "https://www.bing.com/visualsearch",
    howto: "اسحب الصورة إلى المربع أو الصقها، أو اضغط «تصفح» واخترها." },
];

const PRIVATE_V4 = [/^10\./, /^127\./, /^169\.254\./, /^192\.168\./, /^172\.(1[6-9]|2\d|3[01])\./, /^0\./, /^100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\./];

/** رابط http(s) يستطيع محرك عام أن يفتحه: لا عنوان داخلي ولا اسم محلي. */
export function isPublicUrl(url: string | null | undefined): boolean {
  let u: URL;
  try { u = new URL((url ?? "").trim()); } catch { return false; }
  if (u.protocol !== "http:" && u.protocol !== "https:") return false;
  const h = u.hostname.toLowerCase().replace(/^\[|\]$/g, "");
  if (!h || h === "localhost" || /\.(local|internal|lan|localhost)$/.test(h)) return false;
  if (h.includes(":")) return !(h === "::1" || h.startsWith("fc") || h.startsWith("fd") || h.startsWith("fe80"));
  if (/^\d+\.\d+\.\d+\.\d+$/.test(h)) return !PRIVATE_V4.some((r) => r.test(h));
  return h.includes(".");
}

/** روابط «ابحث بهذا الرابط» في المحركات الأربعة، أو قائمة فارغة لرابط غير عام. */
export function byUrlLinks(url: string): { key: string; name: string; url: string }[] {
  if (!isPublicUrl(url)) return [];
  const u = encodeURIComponent(url.trim());
  return ENGINES.map((e) => ({ key: e.key, name: e.name, url: e.byUrl(u) }));
}

// ---------- المكان ----------

const NUM = String.raw`[-+]?\d{1,3}(?:\.\d+)?`;
const PAIR = new RegExp(String.raw`(${NUM})\s*[,،\s]\s*(${NUM})`);

function pair(s: string | null | undefined): [number, number] | null {
  const m = PAIR.exec(s ?? "");
  if (!m) return null;
  const lat = Number(m[1]), lon = Number(m[2]);
  return lat >= -90 && lat <= 90 && lon >= -180 && lon <= 180 ? [lat, lon] : null;
}

/** إحداثيات من رابط خريطة (Google أو OpenStreetMap أو Apple) أو من رقمين «31.95, 35.93». الروابط المختصرة لا تُفتح. */
export function parseLocation(text: string): [number, number] | null {
  let t = (text ?? "").trim();
  try { t = decodeURIComponent(t); } catch { /* يبقى كما هو */ }
  if (!t) return null;
  if (!/^[a-z]+:\/\//i.test(t)) return new RegExp(String.raw`^\s*${NUM}\s*[,،\s]\s*${NUM}\s*$`).test(t) ? pair(t) : null;
  let u: URL;
  try { u = new URL(t); } catch { return null; }
  let m = new RegExp(String.raw`!3d(${NUM})!4d(${NUM})`).exec(t);
  if (m) return pair(`${m[1]},${m[2]}`);
  const q = u.searchParams;
  if (q.get("mlat") && q.get("mlon")) return pair(`${q.get("mlat")},${q.get("mlon")}`);
  for (const k of ["q", "query", "ll", "sll", "daddr", "destination", "center", "coordinate", "near"]) {
    const p = q.get(k) ? pair(q.get(k)) : null;
    if (p) return p;
  }
  m = new RegExp(String.raw`@(${NUM}),(${NUM})`).exec(t);
  if (m) return pair(`${m[1]},${m[2]}`);
  m = new RegExp(String.raw`#map=\d+(?:\.\d+)?/(${NUM})/(${NUM})`).exec(t);
  if (m) return pair(`${m[1]},${m[2]}`);
  m = new RegExp(String.raw`/(?:place|search|dir)/(${NUM}),\s*(${NUM})`).exec(u.pathname);
  if (m) return pair(`${m[1]},${m[2]}`);
  return null;
}

/** رابط مختصر لا يمكن قراءته دون فتحه (والبرنامج لا يفتحه بنفسه). */
export const isShortMapLink = (t: string) => /^(https?:\/\/)?(maps\.app\.goo\.gl|goo\.gl\/maps|maps\.apple\/p)\b/i.test(t.trim());

export const osmLink = (lat: number, lon: number) =>
  `https://www.openstreetmap.org/?mlat=${lat.toFixed(6)}&mlon=${lon.toFixed(6)}#map=17/${lat.toFixed(6)}/${lon.toFixed(6)}`;

export const COMPASS: [string, number][] = [["شمال", 0], ["شمال شرق", 45], ["شرق", 90], ["جنوب شرق", 135], ["جنوب", 180], ["جنوب غرب", 225], ["غرب", 270], ["شمال غرب", 315]];
export const compassAr = (deg: number) => COMPASS[Math.floor((((deg % 360) + 360) % 360 + 22.5) / 45) % 8][0];

/** زاوية البوصلة من نقطة على القرص: الشمال للأعلى، والشرق لليمين. */
export function dialAngle(dx: number, dy: number): number {
  const a = (Math.atan2(dx, -dy) * 180) / Math.PI;
  return Math.round(((a % 360) + 360) % 360);
}

export const mmss = (t: number) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;

/** وقت اللقطة بأعشار الثانية حين لا يكون ثانية كاملة («0:03.4»)، فلا تتكرر التسمية للقطتين في الثانية نفسها. */
export const mmssTenths = (t: number) => {
  const r = Math.round(t * 10) / 10;
  const whole = Math.floor(r);
  const tenth = Math.round((r - whole) * 10);
  return tenth ? `${mmss(whole)}.${tenth}` : mmss(whole);
};
