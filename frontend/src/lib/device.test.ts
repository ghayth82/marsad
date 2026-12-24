import { describe, expect, it } from "vitest";
import { withoutShortcut } from "./device";

describe("اختصار اللصق على الجهاز اللمسي", () => {
  it("يُحذف «Ctrl+V» على اللمس ويبقى على الحاسوب", () => {
    expect(withoutShortcut("أو الصقه من الحافظة (Ctrl+V)، أو", true)).toBe("أو الصقه من الحافظة، أو");
    expect(withoutShortcut("نُسخت. الصقها في محرك البحث بـ Ctrl+V.", true)).toBe("نُسخت. الصقها في محرك البحث.");
    expect(withoutShortcut("أو الصقه من الحافظة (Ctrl+V)، أو", false)).toContain("Ctrl+V");
  });
});
