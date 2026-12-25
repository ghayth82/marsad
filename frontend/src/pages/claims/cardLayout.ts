/** تذييل بطاقة النتيجة (r5 B5، B6): اسم الجهة والتاريخ ورابط المقال كلٌّ في سطره بعد القياس، فلا يتراكبان ولا يخرجان
 * من الصورة، وكل النص داخل المنطقة الآمنة في العمودية (لا يغطيه شريط الرد في قصص واتساب وإنستغرام). */

export type Measurer = { font: string; measureText(t: string): { width: number } };
export type FontFn = (weight: number, size: number) => string;

/** حدود المنطقة الآمنة: أشرطة القصص تغطي نحو 200 بكسل في الأعلى و250 في الأسفل من 1920. */
export function safeZone(H: number, tall: boolean): { top: number; bottom: number } {
  return tall ? { top: 250, bottom: H - 250 } : { top: 40, bottom: H - 60 };
}

/** الرابط دون http(s)://، وإن طال عن العرض: النطاق وحده ثم «…». */
export function shortUrl(ctx: Measurer, url: string, max: number): string {
  const bare = url.replace(/^https?:\/\//, "").replace(/\/$/, "");
  if (ctx.measureText(bare).width <= max) return bare;
  const host = bare.split("/")[0];
  let s = `${host}/…`;
  if (ctx.measureText(s).width <= max) return s;
  s = host;
  while (s.length > 4 && ctx.measureText(`${s}…`).width > max) s = s.slice(0, -1);
  return `${s}…`;
}

/** سطر الجهة: يصغر الخط حتى 26، وإلا يُلفّ على سطرين ويُقصّ الباقي بـ«…». */
export function fitLines(ctx: Measurer, text: string, max: number, font: FontFn, sizes = [34, 30, 26]): { size: number; lines: string[] } {
  for (const s of sizes) {
    ctx.font = font(600, s);
    if (ctx.measureText(text).width <= max) return { size: s, lines: [text] };
  }
  const s = sizes[sizes.length - 1];
  ctx.font = font(600, s);
  const lines: string[] = [];
  let line = "";
  for (const w of text.split(/\s+/)) {
    const t = line ? `${line} ${w}` : w;
    if (ctx.measureText(t).width > max && line) { lines.push(line); line = w; } else line = t;
  }
  if (line) lines.push(line);
  if (lines.length > 2) { lines.length = 2; lines[1] = `${lines[1].replace(/\s+\S*$/, "")}…`; }
  while (lines.some((l) => ctx.measureText(l).width > max)) {  // كلمة واحدة أطول من السطر
    const i = lines.findIndex((l) => ctx.measureText(l).width > max);
    lines[i] = `${lines[i].slice(0, -2)}…`;
  }
  return { size: s, lines };
}

export type Footer = { top: number; org: { size: number; lines: { text: string; y: number }[] }; url: { text: string; y: number } | null };

/** مواضع التذييل من الأسفل إلى الأعلى: الرابط آخر سطر، فوقه الجهة والتاريخ. `top`: أعلى التذييل (يبدأ فوقه التصحيح). */
export function layoutFooter(ctx: Measurer, orgLine: string, url: string, max: number, H: number, tall: boolean, font: FontFn): Footer {
  let y = safeZone(H, tall).bottom;
  let u: Footer["url"] = null;
  if (url) {
    ctx.font = font(600, 28);
    u = { text: shortUrl(ctx, url, max), y };
    y -= 46;
  }
  const o = fitLines(ctx, orgLine, max, font);
  const step = o.size + 10;
  const lines = o.lines.map((text, i) => ({ text, y: y - (o.lines.length - 1 - i) * step }));
  const top = (lines[0]?.y ?? y) - o.size - 6;
  return { top, org: { size: o.size, lines }, url: u };
}
