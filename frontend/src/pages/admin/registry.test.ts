import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { visibleSections } from "../../nav";
import type { Access } from "../../api";
import { GROUPS, LEGACY, legacyTarget, PAGES, pageById, searchSettings, SPECIAL, visiblePages } from "./registry";

const all = (_: string) => true;
const only = (...p: string[]) => (x: string) => p.includes(x);

describe("«الإدارة»: سبع مجموعات وصفحات فرعية (E5)", () => {
  it("سبع مجموعات بأسمائها المعتمدة، ولكل منها صفحة على الأقل", () => {
    expect(GROUPS.map((g) => g.title)).toEqual(["الفريق والأدوار", "المساعد الذكي", "النشر والجمهور", "الربط والشركاء", "الأمان والخصوصية", "البيانات والنسخ", "النظام والتحديثات"]);
    for (const g of GROUPS) expect(PAGES.some((p) => p.group === g.key)).toBe(true);
    expect(SPECIAL.map((p) => p.title)).toEqual(["الإعداد الأول", "المزايا"]);
  });

  it("معرّفات فريدة، وكل «إعدادات مرتبطة» تشير إلى صفحة موجودة أو مسار خارج الإدارة", () => {
    const ids = PAGES.map((p) => p.id);
    expect(new Set(ids).size).toBe(ids.length);
    for (const p of PAGES) for (const r of p.related ?? []) expect(r.startsWith("/") || !!pageById(r)).toBe(true);
  });

  it("كل رابط قديم يتحوّل إلى صفحة موجودة (لا رابط ينكسر)", () => {
    for (const to of Object.values(LEGACY)) expect(pageById(to)).toBeTruthy();
    expect(legacyTarget("users")).toBe("/admin/team/users");
    expect(legacyTarget("health", "#setup")).toBe("/admin/setup");
    expect(legacyTarget("health")).toBe("/admin/system/health");
    expect(legacyTarget("health", "#update")).toBe("/admin/system/updates");
    expect(legacyTarget("settings", "#two-step")).toBe("/admin/security/login");
    expect(legacyTarget("newsroom/policy")).toBe("/admin/public/policy");
    expect(legacyTarget("newsroom")).toBe("/admin/data/sample");
    expect(legacyTarget("users/7")).toBe("/admin/team/users/7");
    expect(legacyTarget("no-such")).toBeNull();
  });

  it("المحرّر (الاعتماد وحده) يرى ما يخصه فقط", () => {
    const ids = visiblePages(only("verdicts.approve")).map((p) => p.id);
    expect(ids).toContain("security/second");
    expect(ids).toContain("assistant/glossary");
    expect(ids).not.toContain("team/users");
    expect(ids).not.toContain("data/backup");
  });

  it("الميزة المطفأة تُخفي صفحتها في الإدارة", () => {
    expect(visiblePages(all, ["/admin/connect/mcp"]).map((p) => p.id)).not.toContain("connect/mcp");
  });
});

describe("البحث في كل إعداد، لا العناوين وحدها", () => {
  const pages = [...SPECIAL, ...PAGES];
  it("اسم إعداد داخل صفحة يجد الصفحة", () => {
    expect(searchSettings("تيليغرام", pages)[0].page.id).toBe("connect/services");
    expect(searchSettings("عبارة المرور", pages).map((h) => h.page.id)).toContain("data/backup");
    expect(searchSettings("الطقس", pages)[0].page.id).toBe("public/pages");
    expect(searchSettings("إنهاء الجلسة", pages)[0].page.id).toBe("security/login");
    expect(searchSettings("المراجعة الثنائية", pages)[0].page.id).toBe("team/approval");
  });
  it("الهمزة والتاء المربوطة لا تمنعان التطابق", () => {
    expect(searchSettings("اعداد الاول", pages)[0].page.id).toBe("admin/setup");
    expect(searchSettings("الصيانه الليليه", pages)[0].page.id).toBe("system/updates");
  });
  it("لا نتائج لكلمة لا وجود لها", () => {
    expect(searchSettings("زززز", pages)).toEqual([]);
  });
});

// كل بطاقة في صفحات الإدارة لها اسم في السجل، فيجدها البحث. إن أضفت بطاقة فأضف اسمها في registry.ts.
describe("سجل الإعدادات كامل", () => {
  const FILES: Record<string, string[]> = {
    "Users.tsx": ["team/users"], "Roles.tsx": ["team/roles"], "Security.tsx": ["security/second"], "Privacy.tsx": ["security/privacy"],
    "PrivacyOut.tsx": ["security/privacy"], "Transparency.tsx": ["public/transparency"], "Partners.tsx": ["connect/partners", "assistant/semantic"],
    "Quality.tsx": ["assistant/quality"], "LabTools.tsx": ["assistant/lab"], "BackupPage.tsx": ["data/backup"], "Glossary.tsx": ["assistant/glossary"],
    "McpAccess.tsx": ["connect/mcp"], "ApiAccess.tsx": ["connect/api"], "Audit.tsx": ["security/audit"], "OpsPanels.tsx": ["system/updates"],
    "Reliability.tsx": ["system/health", "security/login", "data/transfer"],
    "System.tsx": ["team/approval", "data/storage", "data/sanctions", "connect/services", "public/reports", "data/transfer", "security/login", "security/cloud", "data/backup", "system/health"],
    "../deskx/Admin.tsx": ["public/pages"], "../agents/AssistantRules.tsx": ["assistant/rules"], "../agents/AgentsAdmin.tsx": ["assistant/agents"],
  };
  const norm = (s: string) => s.replace(/\s+/g, " ").trim();
  for (const [file, ids] of Object.entries(FILES)) {
    it(file, () => {
      const src = readFileSync(new URL(`./${file}`, import.meta.url), "utf-8");
      const heads = [...src.matchAll(/<h2[^>]*>([^<{]+)/g)].map((m) => norm(m[1])).filter((h) => h.length > 2);
      const known = ids.flatMap((id) => [pageById(id)!.title, ...pageById(id)!.settings]).map(norm);
      for (const h of heads) expect(known.some((k) => k.includes(h) || h.includes(k)), `«${h}» في ${file}`).toBe(true);
    });
  }
});

describe("القائمة تُخفي الميزة المطفأة", () => {
  it("«حدث جارٍ» المطفأ لا يظهر في المسارات", () => {
    const a: Access = { roles: [], overrides: [], effective: ["claims.create", "monitor.view"], features_off: ["crisis"], features_hidden: ["/crisis"] };
    const paths = visibleSections(a, null).map((s) => s.path);
    expect(paths).not.toContain("/crisis");
    expect(paths).toContain("/rumors");
  });
});
