import { describe, expect, it } from "vitest";
import { unreadText } from "./Bell";

describe("unreadText", () => {
  it("يطابق العدد والصفة", () => {
    expect(unreadText(1)).toBe("تنبيه واحد غير مقروء");
    expect(unreadText(2)).toBe("تنبيهان غير مقروءين");
    expect(unreadText(3)).toBe("3 تنبيهات غير مقروءة");
    expect(unreadText(11)).toBe("11 تنبيهًا غير مقروء");
    expect(unreadText(100)).toBe("100 تنبيه غير مقروء");
  });
});
