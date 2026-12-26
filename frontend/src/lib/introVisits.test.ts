import { describe, expect, it } from "vitest";
import { INTRO_VISITS, introVisible } from "./introVisits";

function mem(): Pick<Storage, "getItem" | "setItem"> {
  const m = new Map<string, string>();
  return { getItem: (k) => m.get(k) ?? null, setItem: (k, v) => { m.set(k, v); } };
}

describe("سطر تعريف الصفحة", () => {
  it("يظهر في أول ثلاث جلسات لكل صفحة ثم يختفي", () => {
    const local = mem();
    const seen: boolean[] = [];
    for (let i = 0; i < INTRO_VISITS + 2; i++) seen.push(introVisible("/rumors", local, mem()));
    expect(seen).toEqual([true, true, true, false, false]);
  });
  it("القرار ثابت داخل الجلسة الواحدة (لا يُعدّ كل عرض زيارة)", () => {
    const local = mem(), s = mem();
    for (let i = 0; i < 10; i++) expect(introVisible("/live", local, s)).toBe(true);
    expect(local.getItem("marsad.intro.n:/live")).toBe("1");
  });
  it("كل صفحة بعدّها", () => {
    const local = mem();
    for (let i = 0; i < 4; i++) introVisible("/a", local, mem());
    expect(introVisible("/b", local, mem())).toBe(true);
  });
});
