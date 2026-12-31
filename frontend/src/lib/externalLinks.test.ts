import { describe, expect, it } from "vitest";
import { isExternal } from "./externalLinks";

const HERE = "http://127.0.0.1:8000/claims/5";

describe("الروابط الخارجية في نسخة ويندوز", () => {
  it("موقع آخر يُفتح في المتصفح", () => {
    expect(isExternal("https://lens.google.com/", null, HERE)).toBe(true);
    expect(isExternal("https://yandex.com/images/?rpt=imageview&url=x", "_blank", HERE)).toBe(true);
  });
  it("صفحات البرنامج تبقى في النافذة إلا إن طُلب تبويب جديد", () => {
    expect(isExternal("/claims/6", null, HERE)).toBe(false);
    expect(isExternal("/public/v/abc", "_blank", HERE)).toBe(true);
  });
  it("لا يُفتح غير http(s)", () => {
    expect(isExternal("blob:http://127.0.0.1:8000/x", "_blank", HERE)).toBe(false);
    expect(isExternal("mailto:a@b.c", null, HERE)).toBe(false);
    expect(isExternal("javascript:alert(1)", "_blank", HERE)).toBe(false);
  });
});
