// فحص لغوي (r2 P1-3): countAr يضيف «واحد/واحدة» بنفسه، فصيغة المفرد في الكود مجرّدة دائمًا.
// «ظهور واحد» في الكود تصير «ظهور واحد واحد» على الشاشة.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { countAr } from "./i18n";

function files(dir: string, out: string[] = []): string[] {
  for (const n of readdirSync(dir)) {
    const p = join(dir, n);
    if (statSync(p).isDirectory()) files(p, out);
    else if (/\.(tsx?|ts)$/.test(n) && !/\.test\./.test(n)) out.push(p);
  }
  return out;
}

describe("صيغ العدّ", () => {
  it("لا صيغة مفرد تنتهي بـ«واحد» أو «واحدة»", () => {
    const bad: string[] = [];
    for (const f of files(join(__dirname, ".."))) {
      const src = readFileSync(f, "utf8");
      for (const m of src.matchAll(/one:\s*"([^"]*)"/g)) if (/(^|\s)(واحد|واحدة)$/.test(m[1].trim())) bad.push(`${f}: ${m[1]}`);
    }
    expect(bad).toEqual([]);
  });
  it("المكتب يقول «ظهور واحد في موقع واحد»", () => {
    expect(countAr(1, { one: "ظهور", two: "ظهوران", few: "ظهورات", many: "ظهورًا" })).toBe("ظهور واحد");
  });
});
