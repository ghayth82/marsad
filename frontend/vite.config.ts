import { createHash } from "node:crypto";
import { readFileSync, writeFileSync, existsSync, readdirSync, statSync } from "node:fs";
import { gzipSync } from "node:zlib";
import { join } from "node:path";
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

/** عامل الخدمة: بصمة البناء في اسم ذاكرته (من أسماء الملفات المبنية، وهي تحمل بصماتها)، فيحذف كل بناء ذاكرة ما قبله. */
function swVersion(): Plugin {
  let outDir = "dist";
  let id = "dev";
  return {
    name: "marsad-sw-version",
    apply: "build",
    configResolved(c) { outDir = c.build.outDir; },
    generateBundle(_opts, bundle) {
      id = createHash("sha256").update(Object.keys(bundle).sort().join("|")).digest("hex").slice(0, 12);
    },
    closeBundle() {  // بعد نسخ مجلد public
      const sw = join(outDir, "sw.js");
      if (existsSync(sw)) writeFileSync(sw, readFileSync(sw, "utf-8").replace('const BUILD = "__BUILD__"', `const BUILD = "${id}"`));
    },
  };
}

/** نسخة ‎.gz بجانب كل ملف في assets: الخادم الداخلي (نسخة الجهاز والشبكة المحلية، دون Caddy) يرسلها لمن يقبلها
 * دون ضغط عند كل طلب (marsad/core/static.py). هاتف على 3G يوفّر نحو ثلثي الحجم. */
function precompress(): Plugin {
  let outDir = "dist";
  return {
    name: "marsad-precompress",
    apply: "build",
    configResolved(c) { outDir = c.build.outDir; },
    closeBundle() {
      const dir = join(outDir, "assets");
      if (!existsSync(dir)) return;
      for (const f of readdirSync(dir)) {
        if (!/\.(js|css|svg|json|txt|map)$/.test(f)) continue;
        const p = join(dir, f);
        if (statSync(p).size < 1024) continue;
        writeFileSync(p + ".gz", gzipSync(readFileSync(p), { level: 9 }));
      }
    },
  };
}

export default defineConfig({
  plugins: [react(), swVersion(), precompress()],
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
});
