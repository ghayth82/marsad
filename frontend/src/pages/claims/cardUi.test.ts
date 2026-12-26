import { describe, expect, it } from "vitest";
import { APPROVE_CLICKS, boxState, BOX_TITLE } from "./ActionBox";
import { deskFacts, deskKey, moveSel } from "./ApprovalDesk";
import { serverVerdict } from "../capabilities/Mission";
import { whatsNewFor } from "../../components/WhatsNew";
import { tourStops } from "../../components/Tour";

const base = { pending: false, approved: false, correcting: false, canApprove: false, canPropose: true };

describe("صندوق العمل في بطاقة الشائعة", () => {
  it("يتغيّر بحالة الشائعة: اقترح ← بانتظار اعتمادك ← شارك", () => {
    expect(boxState(base)).toBe("propose");
    expect(boxState({ ...base, pending: true })).toBe("waiting");
    expect(boxState({ ...base, pending: true, canApprove: true })).toBe("approve");
    expect(boxState({ ...base, approved: true })).toBe("share");
    expect(boxState({ ...base, approved: true, correcting: true })).toBe("propose");
    expect(boxState({ ...base, canPropose: false })).toBe("view");
    expect(BOX_TITLE.approve).toBe("بانتظار اعتمادك");
  });
  it("الاعتماد أربع ضغطات على الأكثر", () => {
    expect(APPROVE_CLICKS.after.card).toBeLessThanOrEqual(4);
    expect(APPROVE_CLICKS.after.desk).toBeLessThanOrEqual(4);
    expect(APPROVE_CLICKS.before.desk).toBe(9);
  });
});

describe("مكتب الاعتماد", () => {
  it("المفاتيح بموضعها: A يعتمد والتخطيط العربي مفعّل («ش»)", () => {
    expect(deskKey({ code: "KeyA", key: "ش" })).toBe("approve");
    expect(deskKey({ code: "KeyR", key: "ق" })).toBe("reject");
    expect(deskKey({ code: "KeyJ", key: "ت" })).toBe("down");
    expect(deskKey({ code: "KeyK", key: "ن" })).toBe("up");
    expect(deskKey({ code: "", key: "a" })).toBe("approve");
    expect(deskKey({ code: "Enter", key: "Enter" })).toBe("open");
    expect(deskKey({ code: "KeyX", key: "ء" })).toBe(null);
    expect(moveSel(0, "KeyJ", 3)).toBe(1);
  });
  it("«ظهور واحد في موقع واحد»، لا «ظهور واحد واحد»", () => {
    const f = deskFacts({ age_from: null, due_at: null, reach: { appearances: 1, outlets: 1, tips: 1 } });
    expect(f).toEqual(["ظهور واحد في موقع واحد", "بلاغ واحد من الجمهور"]);
    const g = deskFacts({ age_from: null, due_at: null, reach: { appearances: 2, outlets: 2, tips: 3 } });
    expect(g).toEqual(["ظهوران في موقعين", "3 بلاغات من الجمهور"]);
  });
});

describe("وضع المهمة", () => {
  it("الحكم من الخادم: المقترح المنتظر أولًا، وإلا المعتمد", () => {
    expect(serverVerdict(null)).toBe(null);
    const c = { id: 1, status: "proposed", has_approved: true, proposals: [{ label: "خطأ", evidence_grade: "مؤشر قوي", explanation: "x", status: "proposed" }],
      history: [{ label: "مضلل", evidence_grade: "قاطع", explanation: "y", status: "approved" }] };
    expect(serverVerdict(c)?.label).toBe("خطأ");
    expect(serverVerdict({ ...c, proposals: [] })?.label).toBe("مضلل");
  });
});

describe("ما الجديد والجولة", () => {
  it("ثلاثة روابط على الأكثر بحسب الصلاحية", () => {
    expect(whatsNewFor(() => true).length).toBe(3);
    expect(whatsNewFor((p) => p === "verdicts.approve").map((i) => i.to)).toEqual(["/claims/desk"]);
    expect(whatsNewFor(() => false)).toEqual([]);
  });
  it("«جديد في البرنامج» يذكر صندوق العمل وخطة التحقق", () => {
    const t = tourStops(() => true).find((s) => s.title === "جديد في البرنامج")!.text;
    expect(t).toContain("«شارك الحكم»");
    expect(t).toContain("«خطة تحقق»");
    expect(t).toContain("«راجعتُها كلها»");
  });
});
