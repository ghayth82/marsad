// خريطة مبسّطة وتقريبية لمحافظات الأردن الاثنتي عشرة، مرسومة محليًا (لا خرائط من الشبكة).
// الأشكال تقريبية للتوضيح فقط، والحدود ليست رسمية. النقاط (خط الطول، خط العرض) تُسقط خطيًا على مساحة الرسم.

export type Gov = { name: string; pts: [number, number][]; label?: [number, number]; leader?: boolean };

// نقاط مشتركة بين المحافظات المتجاورة، فتلتقي الحدود دون فراغات
const P = {
  nw: [35.55, 32.70], n1: [35.80, 32.72], n2: [36.05, 32.53], n3: [36.40, 32.38], n4: [36.85, 32.32], ne: [38.80, 33.37],
  iq: [39.30, 32.23], sa1: [39.20, 32.15], m1: [38.00, 31.80], z1: [37.30, 31.59], sa2: [37.00, 31.50], sa3: [38.00, 30.50],
  sa4: [37.50, 30.00], sa5: [36.75, 29.87], aq1: [36.30, 29.60], aq2: [36.07, 29.19], aqc: [35.00, 29.36], w1: [35.15, 30.00],
  w2: [35.25, 30.30], w3: [35.30, 30.50], w4: [35.35, 30.65], w5: [35.40, 30.95], ds1: [35.50, 31.45], ds2: [35.55, 31.75],
  jv1: [35.55, 32.22], jv2: [35.57, 32.38],
  ir1: [35.85, 32.38], ir2: [36.00, 32.40], aj1: [35.80, 32.22], je1: [36.00, 32.20], ma1: [36.35, 32.18],
  b1: [35.90, 32.05], b2: [35.80, 31.85], am1: [36.10, 31.90], am2: [36.30, 31.30], am3: [35.95, 31.55], am4: [35.75, 31.68],
  k1: [35.85, 31.45], k2: [36.40, 31.00], k3: [35.75, 30.95], t1: [35.80, 30.65], aq3: [35.70, 30.25],
} satisfies Record<string, [number, number]>;

const p = (...k: (keyof typeof P)[]) => k.map((x) => P[x] as [number, number]);

export const GOVS: Gov[] = [
  { name: "إربد", pts: p("nw", "n1", "n2", "ir2", "ir1", "jv2") },
  // المحافظات الصغيرة: الاسم والعدد في عمود غرب الخريطة بخط إشارة، فلا تتراكب الأسماء (ويبقى الجدول والنافذة)
  { name: "عجلون", pts: p("jv2", "ir1", "aj1", "jv1"), label: [35.13, 32.33], leader: true },
  { name: "جرش", pts: p("ir1", "ir2", "je1", "aj1"), label: [35.13, 32.56], leader: true },
  { name: "المفرق", pts: p("n2", "n3", "n4", "ne", "iq", "sa1", "m1", "ma1", "je1", "ir2"), label: [37.6, 32.35] },
  { name: "البلقاء", pts: p("jv1", "aj1", "b1", "b2", "ds2"), label: [35.13, 32.09], leader: true },
  { name: "الزرقاء", pts: p("aj1", "je1", "ma1", "m1", "z1", "am1", "b1"), label: [36.9, 31.88] },
  { name: "عمّان", pts: p("b2", "b1", "am1", "z1", "sa2", "am2", "am3", "am4"), label: [36.3, 31.55] },
  { name: "مادبا", pts: p("ds2", "b2", "am4", "am3", "k1", "ds1"), label: [35.13, 31.72], leader: true },
  { name: "الكرك", pts: p("ds1", "k1", "am3", "am2", "k2", "k3", "w5"), label: [35.85, 31.20] },
  { name: "الطفيلة", pts: p("w5", "k3", "t1", "w4"), label: [35.58, 30.80] },
  { name: "معان", pts: p("w4", "t1", "k3", "k2", "am2", "sa2", "sa3", "sa4", "sa5", "aq1", "aq3", "w2", "w3"), label: [36.7, 30.55] },
  { name: "العقبة", pts: p("w2", "aq3", "aq1", "aq2", "aqc", "w1"), label: [35.55, 29.70] },
];

export const VIEW = { w: 420, h: 500, pad: 12 };
const LON0 = 34.9, LON1 = 39.4, LAT0 = 29.1, LAT1 = 33.45;

/** خط الطول والعرض ← نقطة على الرسم (الشمال أعلى). نسبة العرض إلى الطول تقريبية لخط عرض الأردن. */
export function project([lon, lat]: [number, number]): [number, number] {
  const sx = (VIEW.w - 2 * VIEW.pad) / (LON1 - LON0);
  const sy = (VIEW.h - 2 * VIEW.pad) / (LAT1 - LAT0);
  const s = Math.min(sx, sy / 1.18) ;
  return [VIEW.pad + (lon - LON0) * s, VIEW.pad + (LAT1 - lat) * s * 1.18];
}

export function pathOf(g: Gov): string {
  return g.pts.map((pt, i) => { const [x, y] = project(pt); return `${i ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`; }).join("") + "Z";
}

/** موضع الاسم: ما حُدّد يدويًا للمحافظات الصغيرة، وإلا مركز الشكل. */
export function labelAt(g: Gov): [number, number] {
  return g.label ? project(g.label) : centroid(g);
}

/** مركز الشكل على الرسم (لخط الإشارة من الاسم المكتوب خارج المحافظة الصغيرة). */
export function centroid(g: Gov): [number, number] {
  let a = 0, cx = 0, cy = 0;
  const q = g.pts.map(project);
  for (let i = 0; i < q.length; i++) {
    const [x0, y0] = q[i], [x1, y1] = q[(i + 1) % q.length];
    const f = x0 * y1 - x1 * y0;
    a += f; cx += (x0 + x1) * f; cy += (y0 + y1) * f;
  }
  return a ? [cx / (3 * a), cy / (3 * a)] : q[0];
}

/** فئات التدرج (لون واحد بدرجات): الصفر فئة وحده، ثم حتى أربع فئات متساوية حتى الأكبر. */
export function bins(max: number): { from: number; to: number }[] {
  if (max <= 0) return [];
  const n = Math.min(4, max);
  const step = Math.ceil(max / n);
  const out: { from: number; to: number }[] = [];
  for (let a = 1; a <= max; a += step) out.push({ from: a, to: Math.min(max, a + step - 1) });
  return out;
}

/** درجة اللون (0 = بلا ادّعاءات، 1..عدد الفئات) لعدد ما. */
export function level(n: number, b: { from: number; to: number }[]): number {
  if (n <= 0) return 0;
  const i = b.findIndex((x) => n >= x.from && n <= x.to);
  return i < 0 ? b.length : i + 1;
}

/** لون الدرجة: لون التمييز في النمط الحالي، أفتح للأقل وأغمق للأكثر. */
export function shade(lv: number, levels: number): string {
  if (lv <= 0) return "var(--sf2)";
  const pct = Math.round(22 + (78 * lv) / Math.max(1, levels));
  return `color-mix(in srgb, var(--ac) ${pct}%, var(--sf))`;
}
