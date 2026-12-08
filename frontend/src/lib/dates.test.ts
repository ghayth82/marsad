import { describe, expect, it } from "vitest";
import { parseDateAr, toDmy } from "./dates";

describe("التاريخ يوم/شهر/سنة", () => {
  it("يقبل يوم/شهر/سنة بفواصل وأرقام عربية، والصيغة المعيارية", () => {
    expect(parseDateAr("15/12/2026")).toBe("2026-12-15");
    expect(parseDateAr("٥-١-٢٠٢٧")).toBe("2027-01-05");
    expect(parseDateAr("1.3.26")).toBe("2026-03-01");
    expect(parseDateAr("2026-11-26")).toBe("2026-11-26");
  });
  it("يرفض المستحيل: 31/2، شهر 13، سنة خارج 1900–2100", () => {
    expect(parseDateAr("31/2/2026")).toBe("");
    expect(parseDateAr("1/13/2026")).toBe("");
    expect(parseDateAr("1/1/1800")).toBe("");
    expect(parseDateAr("12/2026")).toBe("");
  });
  it("العرض يوم/شهر/سنة دون أصفار في أوله", () => {
    expect(toDmy("2026-12-05")).toBe("5/12/2026");
    expect(toDmy("")).toBe("");
  });
});
