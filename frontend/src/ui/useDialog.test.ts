import { describe, expect, it } from "vitest";
import { nextFocus } from "./useDialog";

describe("nextFocus", () => {
  it("يدور داخل الحوار", () => {
    expect(nextFocus(2, 3, false)).toBe(0);
    expect(nextFocus(0, 3, true)).toBe(2);
    expect(nextFocus(1, 3, false)).toBe(2);
  });
  it("من خارج الحوار إلى أوله أو آخره", () => {
    expect(nextFocus(-1, 3, false)).toBe(0);
    expect(nextFocus(-1, 3, true)).toBe(2);
  });
  it("لا عناصر", () => {
    expect(nextFocus(0, 0, false)).toBe(-1);
  });
});
