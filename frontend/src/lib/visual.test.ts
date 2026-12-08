import { describe, expect, it } from "vitest";
import { byUrlLinks, compassAr, dialAngle, isPublicUrl, isShortMapLink, osmLink, parseLocation } from "./visual";

describe("البحث العكسي", () => {
  it("أربعة محركات لرابط عام، والرابط مُرمَّز", () => {
    const l = byUrlLinks("https://example.com/x.jpg?a=1&b=2");
    expect(l.map((x) => x.key)).toEqual(["google", "yandex", "tineye", "bing"]);
    expect(l[0].url).toContain("url=https%3A%2F%2Fexample.com%2Fx.jpg%3Fa%3D1%26b%3D2");
  });
  it("لا روابط لعنوان داخلي أو محلي", () => {
    for (const u of ["http://127.0.0.1:8000/x.jpg", "http://localhost/x.jpg", "http://192.168.1.4/x.jpg", "http://10.0.0.2/a.png",
      "http://172.20.1.1/a", "http://server.local/x.jpg", "http://intranet/x", "file:///c:/x.jpg", "javascript:alert(1)", "", "/api/labs/files/ab"]) {
      expect(isPublicUrl(u), u).toBe(false);
      expect(byUrlLinks(u)).toEqual([]);
    }
    expect(isPublicUrl("https://8.8.8.8/x.jpg")).toBe(true);
  });
});

describe("تحليل روابط الخرائط", () => {
  const cases: [string, [number, number]][] = [
    ["https://www.google.com/maps/place/Amman/@31.9539494,35.910635,13z/data=!3m1!4b1!4m6!3m5!1s0x15!8m2!3d31.9539494!4d35.910635", [31.9539494, 35.910635]],
    ["https://www.google.com/maps/@31.95,35.93,15z", [31.95, 35.93]],
    ["https://maps.google.com/?q=31.9454,35.9284", [31.9454, 35.9284]],
    ["https://www.google.com/maps/search/?api=1&query=29.53%2C35.0", [29.53, 35.0]],
    ["https://www.openstreetmap.org/?mlat=31.95&mlon=35.93#map=16/31.95/35.93", [31.95, 35.93]],
    ["https://www.openstreetmap.org/#map=17/32.55603/35.85117", [32.55603, 35.85117]],
    ["https://maps.apple.com/?ll=31.95,35.91&q=Amman", [31.95, 35.91]],
    ["https://maps.apple.com/?address=Amman&coordinate=31.9,35.9", [31.9, 35.9]],
    ["31.95, 35.93", [31.95, 35.93]],
    ["31.95،35.93", [31.95, 35.93]],
    ["-33.86 151.21", [-33.86, 151.21]],
  ];
  it.each(cases)("%s", (t, want) => { expect(parseLocation(t)).toEqual(want); });
  it("يرفض ما لا إحداثيات فيه", () => {
    for (const t of ["", "عمّان", "https://maps.app.goo.gl/abc123", "https://www.google.com/maps/place/Amman", "95, 200"]) expect(parseLocation(t)).toBeNull();
    expect(isShortMapLink("https://maps.app.goo.gl/abc123")).toBe(true);
    expect(isShortMapLink("https://www.google.com/maps/@1,2,3z")).toBe(false);
  });
  it("رابط OpenStreetMap", () => { expect(osmLink(31.95, 35.93)).toBe("https://www.openstreetmap.org/?mlat=31.950000&mlon=35.930000#map=17/31.950000/35.930000"); });
});

describe("البوصلة", () => {
  it("الاتجاهات بالكلمات", () => {
    expect(compassAr(0)).toBe("شمال"); expect(compassAr(359)).toBe("شمال"); expect(compassAr(90)).toBe("شرق");
    expect(compassAr(200)).toBe("جنوب"); expect(compassAr(-90)).toBe("غرب"); expect(compassAr(300)).toBe("شمال غرب");
  });
  it("القرص: الشمال للأعلى والشرق لليمين", () => {
    expect(dialAngle(0, -10)).toBe(0); expect(dialAngle(10, 0)).toBe(90); expect(dialAngle(0, 10)).toBe(180); expect(dialAngle(-10, 0)).toBe(270);
  });
});

import { mmssTenths } from "./visual";

describe("وقت اللقطة بأعشار الثانية", () => {
  it("يُظهر العُشر حين يوجد ولا يكرر التسمية", () => {
    expect(mmssTenths(3.4)).toBe("0:03.4");
    expect(mmssTenths(3)).toBe("0:03");
    expect(mmssTenths(63.95)).toBe("1:04");
    expect(mmssTenths(3.0)).not.toBe(mmssTenths(3.5));
  });
});
