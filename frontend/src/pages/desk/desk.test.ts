import { describe, expect, it } from "vitest";
import { leftText } from "./Foi";
import { methodHref } from "./Contacts";
import { gateMessage } from "../../components/Prepublish";

describe("طلبات المعلومات: ما بقي من المهلة بكلمات", () => {
  it("بقي، اليوم، متأخر، وبلا مهلة بعد الرد", () => {
    expect(leftText({ days_left: 3, status: "submitted" })).toBe("بقي 3 أيام");
    expect(leftText({ days_left: 1, status: "submitted" })).toBe("بقي يوم واحد");
    expect(leftText({ days_left: 0, status: "waiting" })).toBe("تنتهي المهلة اليوم");
    expect(leftText({ days_left: -2, status: "late" })).toBe("متأخر يومان");
    expect(leftText({ days_left: -11, status: "late" })).toBe("متأخر 11 يومًا");
    expect(leftText({ days_left: null, status: "answered" })).toBe("");
  });
});

describe("دفتر المصادر: روابط التواصل", () => {
  it("هاتف وبريد فقط، وما عداهما نص", () => {
    expect(methodHref({ kind: "mobile", value: "+962 79 000-0000" })).toBe("tel:+962790000000");
    expect(methodHref({ kind: "email", value: "a@b.org" })).toBe("mailto:a@b.org");
    expect(methodHref({ kind: "email", value: "ليس بريدًا" })).toBeNull();
    expect(methodHref({ kind: "address", value: "عمان" })).toBeNull();
    expect(methodHref({ kind: "phone", value: "javascript:alert(1)" })).toBeNull();
  });
});

describe("قبل النشر: رسالة الإيقاف", () => {
  it("تقول ما المطلوب قبل الاعتماد أو التصدير", () => {
    expect(gateMessage("claim")).toContain("قبل الاعتماد");
    expect(gateMessage("draft")).toContain("قبل التصدير");
    expect(gateMessage("claim", true)).toContain("تغيّر النص");
    expect(gateMessage("claim")).toContain("تجاوز مع سبب");
  });
});
