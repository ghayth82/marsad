import { describe, expect, it } from "vitest";
import { type FieldItem, flush, formOf, memoryStore, sha256Hex } from "./fieldQueue";

const item = (id: string, at: string): FieldItem => ({
  id, name: `${id}.jpg`, type: "image/jpeg", blob: new Blob([id]), sha: "a".repeat(64), captured_at: at,
  target: { claim_id: 7, label: "x" }, loc: { lat: 31.95, lon: 35.93, accuracy: 10 }, note: "", tries: 0,
});

describe("التقط من الميدان: الطابور دون اتصال", () => {
  it("يحسب البصمة على الجهاز", async () => {
    const h = await sha256Hex(new TextEncoder().encode("abc").buffer as ArrayBuffer);
    expect(h).toBe("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
  });

  it("يرفع بالترتيب، ويتوقف عند انقطاع الاتصال ويُبقي الباقي", async () => {
    const s = memoryStore();
    await s.put(item("b", "2026-12-24T10:01:00Z"));
    await s.put(item("a", "2026-12-24T10:00:00Z"));
    await s.put(item("c", "2026-12-24T10:02:00Z"));
    const seen: string[] = [];
    const r = await flush(s, async (x) => {
      seen.push(x.id);
      if (x.id === "b") throw Object.assign(new Error("offline"), { status: 0 });
      return { sealed: true, duplicate: false };
    });
    expect(seen).toEqual(["a", "b"]);
    expect(r).toEqual({ sent: 1, left: 2, sealed: 1 });
    const left = await s.all();
    expect(left.find((x) => x.id === "b")?.tries).toBe(1);
    expect(left.find((x) => x.id === "b")?.error).toBe("");
  });

  it("ما يرفضه الخادم يبقى بسببه ولا يوقف البقية", async () => {
    const s = memoryStore();
    await s.put(item("a", "1"));
    await s.put(item("b", "2"));
    const r = await flush(s, async (x) => {
      if (x.id === "a") throw Object.assign(new Error("الشائعة غير موجودة."), { status: 422 });
      return { sealed: false, duplicate: false };
    });
    expect(r.sent).toBe(1);
    expect((await s.all())[0].error).toBe("الشائعة غير موجودة.");
  });

  it("النموذج يحمل رقم اللقطة والبصمة والموقع", () => {
    const f = formOf(item("z", "2026-12-24T10:00:00Z"));
    expect(f.get("client_id")).toBe("z");
    expect(f.get("device_sha")).toBe("a".repeat(64));
    expect(f.get("lat")).toBe("31.95");
    expect(f.get("claim_id")).toBe("7");
  });
});
