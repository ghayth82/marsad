// إضافات بطاقة النتيجة (25 ديسمبر، الجولة الثالثة): «رمز التحقق» وشعار الجهة في زاوية ثابتة، وصورة الشائعة مختومة،
// والمقاس الثالث 1200×630 لمعاينة المشاركة، والنص البديل داخل ملف PNG (iTXt Description).

export type CardSize = "square" | "feed" | "story" | "wide";
export type CardOpts = { size?: CardSize; code?: string; logo?: HTMLImageElement | null; stamp?: HTMLImageElement | null; stampNote?: string };

export const SIZE_AR: Record<CardSize, string> = { square: "مربعة", feed: "طولية 4:5", story: "عمودية", wide: "معاينة الرابط" };

export function cardDims(size: CardSize): [number, number] {
  return size === "story" ? [1080, 1920] : size === "feed" ? [1080, 1350] : size === "wide" ? [1200, 630] : [1080, 1080];
}

/** لون نص التصحيح: الكهرماني الغامق على الخلفية الفاتحة، والفاتح (#F59E0B ≈ 8:1) على الداكنة. */
export function amberFor(bg: string): string {
  const m = /^#?([0-9a-f]{6})$/i.exec(bg.trim());
  if (!m) return "#B45309";
  const n = parseInt(m[1], 16);
  const lum = (0.2126 * ((n >> 16) & 255) + 0.7152 * ((n >> 8) & 255) + 0.0722 * (n & 255)) / 255;
  return lum < 0.45 ? "#F59E0B" : "#B45309";
}

/** الرمز والشعار وصورة الشائعة المختومة، داخل المنطقة الآمنة (لا تغطيها أشرطة القصص). */
export function overlay(ctx: CanvasRenderingContext2D, W: number, H: number, o: CardOpts, mu: string, band: string, label: string, region?: { top: number; bottom: number }) {
  const font = (w: number, s: number) => `${w} ${s}px "Noto Sans Arabic", "IBM Plex Sans Arabic", sans-serif`;
  const safeTop = H >= 1900 ? 250 : 40;
  if (o.logo && o.logo.width) {
    const h = 72, w = Math.min(220, (o.logo.width / o.logo.height) * h);
    ctx.drawImage(o.logo, 60, safeTop, w, h);  // الزاوية اليسرى العليا دائمًا
  }
  if (o.code) {
    ctx.save(); ctx.direction = "rtl"; ctx.textAlign = "left"; ctx.fillStyle = mu; ctx.font = font(600, 26);
    ctx.fillText(`رمز التحقق ${o.code}`, 60, (o.logo ? safeTop + 110 : safeTop + 30));
    ctx.restore();
  }
  if (o.stamp && o.stamp.width && region && region.bottom - region.top > 220) {
    const room = region.bottom - region.top - 20;
    const h = Math.min(room, 520), w = Math.min(W - 160, (o.stamp.width / o.stamp.height) * h);
    const x = (W - w) / 2, y = region.top + (room - h) / 2;
    ctx.save();
    ctx.filter = "grayscale(1) opacity(0.75)";
    ctx.drawImage(o.stamp, x, y, w, h * (w / ((o.stamp.width / o.stamp.height) * h)));
    ctx.filter = "none";
    ctx.translate(x + w / 2, y + h / 2); ctx.rotate(-Math.PI / 9);
    ctx.fillStyle = band; ctx.globalAlpha = 0.9; ctx.fillRect(-w, -44, w * 2, 88); ctx.globalAlpha = 1;
    ctx.fillStyle = "#FFFFFF"; ctx.font = font(800, 56); ctx.textAlign = "center"; ctx.direction = "rtl"; ctx.fillText(label, 0, 20);
    ctx.restore();
    if (o.stampNote) { ctx.save(); ctx.direction = "rtl"; ctx.textAlign = "center"; ctx.fillStyle = mu; ctx.font = font(600, 28); ctx.fillText(o.stampNote, W / 2, y + h + 36); ctx.restore(); }
  }
}

/** معاينة المشاركة 1200×630: الحكم والحقيقة فقط بخط كبير، ثم «يُتداول» صغيرًا، والجهة. */
export function drawWide(cv: HTMLCanvasElement, d: { label: string; truth?: string; explanation: string; claim: string; claim_short?: string; org: string; date: string },
  colors: { bg: string; tx: string; mu: string; band: string; fg: string }) {
  const W = 1200, H = 630;
  cv.width = W; cv.height = H;
  const ctx = cv.getContext("2d")!;
  const font = (w: number, s: number) => `${w} ${s}px "Noto Sans Arabic", "IBM Plex Sans Arabic", sans-serif`;
  ctx.fillStyle = colors.bg; ctx.fillRect(0, 0, W, H);
  ctx.fillStyle = colors.band; ctx.fillRect(0, 0, W, 16);
  ctx.direction = "rtl"; ctx.textAlign = "right";
  const R = W - 70, max = W - 140;
  ctx.font = font(700, 64);
  const lw = ctx.measureText(d.label).width + 70;
  ctx.fillStyle = colors.band; ctx.beginPath(); ctx.roundRect(R - lw, 60, lw, 96, 48); ctx.fill();
  ctx.fillStyle = colors.fg; ctx.fillText(d.label, R - 35, 130);
  const lines = (t: string, f: string, n: number) => {
    ctx.font = f; const out: string[] = []; let line = "";
    for (const w of t.split(/\s+/)) { const x = line ? `${line} ${w}` : w; if (ctx.measureText(x).width > max && line) { out.push(line); line = w; } else line = x; }
    if (line) out.push(line);
    if (out.length > n) { out.length = n; out[n - 1] = `${out[n - 1].replace(/\s+\S*$/, "")}…`; }
    return out;
  };
  let y = 220;
  ctx.fillStyle = colors.tx;
  for (const l of lines(d.truth || d.explanation, font(700, 46), 4)) { ctx.font = font(700, 46); ctx.fillText(l, R, y); y += 62; }
  ctx.fillStyle = colors.mu;
  for (const l of lines(`يُتداول: «${d.claim_short || d.claim}»`, font(400, 30), 1)) { ctx.font = font(400, 30); ctx.fillText(l, R, Math.min(y + 20, H - 90)); }
  ctx.font = font(600, 30); ctx.fillText(`${d.org} · ${d.date}`, R, H - 40);
}

// ---------- النص البديل داخل PNG ----------

const CRC = (() => { const t = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } return t; })();
function crc32(b: Uint8Array): number { let c = 0xffffffff; for (const x of b) c = CRC[(c ^ x) & 255] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; }

/** يضيف وصف الصورة (النص البديل) في مقطع iTXt بعد IHDR، فتقرؤه البرامج التي تدعمه. */
export function pngWithText(png: Uint8Array, text: string, key = "Description"): Uint8Array {
  if (png.length < 33 || png[0] !== 0x89) return png;
  const enc = new TextEncoder();
  const data = new Uint8Array([...enc.encode(key), 0, 0, 0, ...enc.encode("ar"), 0, 0, ...enc.encode(text)]);
  const type = enc.encode("iTXt");
  const chunk = new Uint8Array(12 + data.length);
  const dv = new DataView(chunk.buffer);
  dv.setUint32(0, data.length);
  chunk.set(type, 4); chunk.set(data, 8);
  dv.setUint32(8 + data.length, crc32(new Uint8Array([...type, ...data])));
  const at = 33;  // التوقيع 8 + IHDR 25
  const out = new Uint8Array(png.length + chunk.length);
  out.set(png.subarray(0, at)); out.set(chunk, at); out.set(png.subarray(at), at + chunk.length);
  return out;
}

export function dataUrlBytes(u: string): Uint8Array {
  const b = atob(u.split(",", 2)[1] ?? "");
  const out = new Uint8Array(b.length);
  for (let i = 0; i < b.length; i++) out[i] = b.charCodeAt(i);
  return out;
}

export function loadImage(src: string): Promise<HTMLImageElement | null> {
  return new Promise((res) => { const im = new Image(); im.onload = () => res(im); im.onerror = () => res(null); im.src = src; });
}
