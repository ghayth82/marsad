import { describe, expect, it } from "vitest";
import { sharedBody } from "./pwa";

describe("المشاركة من الهاتف", () => {
  it("يجمع النص والرابط دون تكرار", () => {
    expect(sharedBody("عنوان", "شاهد هذا https://a.example/x", "https://a.example/x")).toBe("شاهد هذا https://a.example/x");
    expect(sharedBody("عنوان", "نص", "https://a.example/x")).toBe("نص\nhttps://a.example/x");
    expect(sharedBody("عنوان الخبر", "", "")).toBe("عنوان الخبر");
    expect(sharedBody("", "", "")).toBe("");
  });
});
