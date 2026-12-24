import { describe, expect, it } from "vitest";
import { activeDestination, activeTab, isLearner, navDestinations, navSections, visibleSections } from "./nav";
import type { Access } from "./api";

const role = (key: string, permissions: string[], active = true) => ({ key, name_ar: key, expires_at: null, active, permissions });
const dests = (a: Access, as: string | null = null) => navDestinations(a, as).map((d) => d.ar);
const tabs = (a: Access, key: string, as: string | null = null) => navDestinations(a, as).find((d) => d.key === key)?.sections.map((s) => s.ar) ?? [];

describe("الوجهات والتبويبات حسب الأدوار", () => {
  it("المدرّس: التدريب وجهة رئيسية", () => {
    const t = ["training.participate", "training.manage", "classes.teach"];
    const a: Access = { roles: [role("teacher", t)], overrides: [], effective: t };
    expect(isLearner(a, null)).toBe(true);
    expect(dests(a)).toEqual(["الرئيسية", "تعلّم", "الإعدادات"]);
  });

  it("المتدرّب يرى الرئيسية والتدريب وجهةً رئيسية والإعدادات (تفضيلاتي)؛ الدليل زر «؟» لا بند", () => {
    const a: Access = { roles: [role("trainee", ["training.participate"])], overrides: [], effective: ["training.participate"] };
    expect(dests(a)).toEqual(["الرئيسية", "تعلّم", "الإعدادات"]);
    expect(tabs(a, "settings")).toEqual(["تفضيلاتي"]);
    expect(activeDestination("/training/lessons", navDestinations(a, null))?.key).toBe("training");
    expect(visibleSections(a, null).map((s) => s.path)).toContain("/help");
    expect(navSections(a, null).map((s) => s.path)).not.toContain("/help");
  });

  it("المدير يرى الوجهات (الرئيسية وست غيرها و«تعلّم») بتبويباتها", () => {
    const all = ["sources.view", "sources.manage", "monitor.view", "claims.create", "verdicts.propose", "verdicts.approve", "labs.use",
      "cases.create", "stories.write", "stories.approve", "ratings.view", "stats.view", "engines.use", "engines.manage",
      "training.participate", "users.manage", "system.manage"];
    const a: Access = { roles: [], overrides: [], effective: all };
    expect(dests(a)).toEqual(["الرئيسية", "الأخبار", "التحقق", "التحقيقات", "التقارير", "تعلّم", "الإعدادات"]);
    expect(tabs(a, "news")).toEqual(["الرصد", "القصص", "المصادر"]);
    expect(tabs(a, "verify")).toEqual(["الشائعات", "الحملات المنسّقة", "الصور والفيديو", "الصوت", "أدوات التحقق"]);
    expect(tabs(a, "investigate")).toEqual(["تحقيقاتي", "بناء القصة", "الأشخاص والجهات"]);
    expect(tabs(a, "reports")).toEqual(["التقارير", "المرصد العام", "الإحصاءات", "تقييم المواقع"]);
    expect(tabs(a, "settings")).toEqual(["المساعد الذكي", "الإدارة", "تفضيلاتي"]);
    expect(tabs(a, "training")).toEqual(["التدريب"]);
    expect(isLearner(a, null)).toBe(false);
    expect(navDestinations(a, null).find((d) => d.key === "news")?.to).toBe("/live");
  });

  it("دوران معًا يجمعان التبويبات، و«عرض كـ» يركّز على دور واحد", () => {
    const j = ["sources.view", "monitor.view", "claims.create", "labs.use"];
    const r = ["sources.view", "monitor.view", "ratings.view", "data.export"];
    const a: Access = { roles: [role("journalist", j), role("researcher", r)], overrides: [], effective: [...new Set([...j, ...r])] };
    expect(tabs(a, "reports")).toContain("تقييم المواقع");
    expect(tabs(a, "verify")).toContain("الصور والفيديو");
    expect(tabs(a, "verify", "researcher")).not.toContain("الصور والفيديو");
    expect(tabs(a, "reports", "researcher")).toContain("تقييم المواقع");
    expect(visibleSections(a, "researcher").map((s) => s.path)).not.toContain("/claims");
  });

  it("الصلاحية المسحوبة فرديًا لا تعود عبر «عرض كـ»", () => {
    const a: Access = { roles: [role("researcher", ["ratings.view", "data.export"])], overrides: [], effective: ["data.export"] };
    expect(visibleSections(a, "researcher").map((s) => s.path)).not.toContain("/ratings");
    expect(dests(a, "researcher")).not.toContain("التقارير");
  });

  it("الشائعات والادّعاء شاشة واحدة: بند واحد، وبطاقة الادّعاء تُضيء «الشائعات»", () => {
    const a: Access = { roles: [], overrides: [], effective: ["claims.create", "monitor.view"] };
    expect(visibleSections(a, null).map((s) => s.path)).toContain("/claims");
    const labels = navSections(a, null).map((s) => s.ar);
    expect(labels).toContain("الشائعات");
    expect(labels).not.toContain("الادّعاء");
    expect(activeTab("/claims/12")).toBe("/rumors");
    expect(activeTab("/rumors")).toBe("/rumors");
    expect(activeDestination("/claims/12")?.key).toBe("verify");
    // المحرّر الذي يعتمد الأحكام فقط يصل إلى الشائعات أيضًا
    const ed: Access = { roles: [], overrides: [], effective: ["verdicts.approve"] };
    expect(tabs(ed, "verify")).toContain("الشائعات");
  });

  it("تبويب واحد نشط لكل مسار، والمسارات المتشابهة لا تختلط", () => {
    expect(activeTab("/")).toBe("/");
    expect(activeTab("/stories/4")).toBe("/stories");
    expect(activeTab("/story-builder/2")).toBe("/story-builder");
    expect(activeTab("/admin/users")).toBe("/admin");
    expect(activeTab("/item/5")).toBe("/live");
    expect(activeTab("/tools/transcripts/3")).toBe("/audio-lab");
    expect(activeTab("/help")).toBe("/help");
    expect(activeDestination("/help")).toBeUndefined();
    expect(activeDestination("/me")?.key).toBe("settings");
  });

  it("الصحفي الذي يملك التدريب: «تعلّم» وجهة قبل الإعدادات", () => {
    const j = ["sources.view", "monitor.view", "claims.create", "labs.use", "training.participate"];
    const a: Access = { roles: [role("journalist", j)], overrides: [], effective: j };
    const d = dests(a);
    expect(d.indexOf("تعلّم")).toBe(d.indexOf("الإعدادات") - 1);
    expect(tabs(a, "settings")).not.toContain("التدريب");
  });

  it("الإدارة تظهر لمن يملك إدارة المستخدمين وحدها", () => {
    const a: Access = { roles: [], overrides: [], effective: ["users.manage"] };
    expect(tabs(a, "settings")).toContain("الإدارة");
  });
});
