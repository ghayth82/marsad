import { createHash } from "node:crypto";
import { readFileSync, writeFileSync, existsSync } from "node:fs";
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

export default defineConfig({
  plugins: [react(), swVersion()],
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
});
