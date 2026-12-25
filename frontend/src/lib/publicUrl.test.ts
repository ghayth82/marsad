import { describe, expect, it } from "vitest";
import { internalHost, publicUrl } from "./publicUrl";

describe("عنوان الصفحات العامة", () => {
  it("يُبنى الرابط من العنوان العام إن كُتب", () => {
    expect(publicUrl("/public/tip", "https://fact.example.org")).toBe("https://fact.example.org/public/tip");
  });
  it("العناوين الداخلية لا يفتحها الجمهور", () => {
    for (const u of ["http://127.0.0.1:8000/x", "http://localhost/x", "http://192.168.1.5/x", "http://10.0.0.2/x", "http://marsad/x", "http://172.20.1.1/x"])
      expect(internalHost(u)).toBe(true);
    expect(internalHost("https://fact.example.org/public/v/abc")).toBe(false);
  });
});
