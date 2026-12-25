// حد حجم الواجهة الأولى: هاتف على 3G بطيء (400 كيلوبت) كان ينتظر 22 ثانية قبل شاشة الدخول.
// الملف الرئيسي (index-*.js) مضغوطًا أقل من 200 كيلوبايت، وإلا يفشل البناء في CI. الاستعمال: node scripts/bundle-budget.mjs dist
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { gzipSync } from "node:zlib";

const dir = join(process.argv[2] || "dist", "assets");
const LIMIT = 200 * 1024;
const main = readdirSync(dir).filter((f) => /^index-.*\.js$/.test(f));
let bad = false;
for (const f of main) {
  const gz = gzipSync(readFileSync(join(dir, f)), { level: 9 }).length;
  console.log(`${f}: ${(gz / 1024).toFixed(0)} KB gzip (الحد ${LIMIT / 1024})`);
  if (gz > LIMIT) bad = true;
}
if (!main.length) { console.error("لا ملف رئيسي في", dir); process.exit(1); }
if (bad) { console.error("الواجهة الأولى أكبر من الحد: حمّل الصفحة الجديدة بـ lazy() بدل استيرادها في main.tsx"); process.exit(1); }
