import { describe, expect, it } from "vitest";
import { PREVIEW_MAX, TEXT_LIMIT, previewText, textBytes } from "./SmartInput";

describe("previewText", () => {
  it("النص القصير كما هو", () => {
    expect(previewText("مرحبا")).toEqual({ text: "مرحبا", cut: false });
  });
  it("النص الضخم يُقص ويُختم بـ«…»", () => {
    const big = "س".repeat(540 * 1024);
    const p = previewText(big);
    expect(p.cut).toBe(true);
    expect(p.text.length).toBe(PREVIEW_MAX + 1);
    expect(p.text.endsWith("…")).toBe(true);
  });
});

describe("textBytes", () => {
  it("يحسب UTF-8", () => {
    expect(textBytes("")).toBe(0);
    expect(textBytes("abc")).toBe(3);
    expect(textBytes("ع")).toBe(2);
  });
  it("540 كيلوبايت فوق الحد", () => {
    expect(textBytes("a".repeat(540 * 1024)) > TEXT_LIMIT).toBe(true);
  });
});

import { detFresh } from "./SmartInput";

describe("لا يُحفظ نص قديم", () => {
  it("التعرّف على «أ» ثم كتابة «ب»: الزر معطّل حتى يُعاد التعرّف", () => {
    expect(detFresh(true, false, "أ", "أ")).toBe(true);
    expect(detFresh(true, false, "أ", "ب")).toBe(false);
    expect(detFresh(true, true, "ب", "ب")).toBe(false);
  });
  it("فشل التعرّف بعد التغيير يُبقي الزر معطّلًا", () => {
    expect(detFresh(true, false, null, "ب")).toBe(false);
  });
});
