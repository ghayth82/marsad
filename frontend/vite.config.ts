import { createHash } from "node:crypto";
import { readFileSync, writeFileSync, existsSync, readdirSync, statSync } from "node:fs";
import { gzipSync } from "node:zlib";
import { join } from "node:path";
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

/** عامل الخدمة: بصمة البناء في اسم ذاكرته (من أسماء الملفات المبنية، وهي تحمل بصماتها)، فيحذف كل بناء ذاكرة ما قبله. */
/** صفحات تعمل دون اتصال من أول فتح (شريط «لا اتصال» يعد بها): الدليل و«التقط من الميدان». */
export const OFFLINE_PAGES = [/src\/pages\/Help\.tsx$/, /src\/pages\/help\/ManualPage\.tsx$/, /src\/pages\/deskx\/DeskTools\.tsx$/];

type Chunkish = { type: string; imports?: string[]; dynamicImports?: string[]; moduleIds?: string[]; viteMetadata?: { importedCss?: Set<string> } };

/** ملفات الصفحات أعلاه وما تستورده (JS وCSS)، بأسمائها المبنية: يحفظها عامل الخدمة عند تثبيته. */
export function offlineFiles(bundle: Record<string, Chunkish>, pages: RegExp[] = OFFLINE_PAGES): string[] {
  const out = new Set<string>();
  const visit = (name: string) => {
    const c = bundle[name];
    if (!c || c.type !== "chunk" || out.has(name)) return;
    out.add(name);
    (c.imports ?? []).forEach(visit);
    for (const css of c.viteMetadata?.importedCss ?? []) out.add(css);
  };
  for (const [name, c] of Object.entries(bundle)) {
    if (c.type === "chunk" && (c.moduleIds ?? []).some((m) => pages.some((r) => r.test(m.replace(/\\/g, "/"))))) visit(name);
  }
  return [...out].sort().map((f) => `/${f}`);
}

function swVersion(): Plugin {
  let outDir = "dist";
  let id = "dev";
  let offline: string[] = [];
  return {
    name: "marsad-sw-version",
    apply: "build",
    configResolved(c) { outDir = c.build.outDir; },
    generateBundle(_opts, bundle) {
      id = createHash("sha256").update(Object.keys(bundle).sort().join("|")).digest("hex").slice(0, 12);
      offline = offlineFiles(bundle as unknown as Record<string, Chunkish>);
    },
    closeBundle() {  // بعد نسخ مجلد public
      const sw = join(outDir, "sw.js");
      if (existsSync(sw)) writeFileSync(sw, readFileSync(sw, "utf-8").replace('const BUILD = "__BUILD__"', `const BUILD = "${id}"`)
        .replace("const OFFLINE = [];", `const OFFLINE = ${JSON.stringify(offline)};`));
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
