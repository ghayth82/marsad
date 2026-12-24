import { describe, expect, it } from "vitest";
import { docTitle } from "./doctitle";

describe("docTitle", () => {
  it("يسمّي الشائعة برقمها ونصها المقصوص", () => {
    expect(docTitle("شائعة", 12, "الحكومة تقرر تعطيل الدوام في كل مدارس المملكة يوم الأحد القادم بسبب المنخفض")).toBe(
      "شائعة #12: الحكومة تقرر تعطيل الدوام في كل مدارس المملكة يوم…");
    expect(docTitle("شائعة", 3, "نص قصير")).toBe("شائعة #3: نص قصير");
  });
});
