import { describe, expect, it, vi } from "vitest";
import { Sha256, sha256File } from "./sha256";
import { isChunkError, withRetry } from "./chunkRetry";
import { clearIdentity, loadIdentity, offlineAllowed, saveIdentity } from "./offlineIdentity";
import { visibleInterval } from "./visible";

const hexOf = async (b: Uint8Array) => Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", b))).map((x) => x.toString(16).padStart(2, "0")).join("");

describe("SHA-256 التراكمي", () => {
  it("يطابق crypto.subtle مهما قُطّع الملف", async () => {
    expect(new Sha256().update(new TextEncoder().encode("abc")).hex()).toBe("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
    expect(new Sha256().hex()).toBe("e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
    const data = new Uint8Array(200_003).map((_, i) => (i * 31 + 7) & 255);
    const want = await hexOf(data);
    for (const step of [1, 63, 64, 65, 4096, 100_000]) {
      const s = new Sha256();
      for (let o = 0; o < data.length; o += step) s.update(data.subarray(o, o + step));
      expect(s.hex()).toBe(want);
    }
  });
  it("ملف كبير يُحسب قطعًا", async () => {
    const big = new Uint8Array(17 * 1024 * 1024).map((_, i) => i & 255);
    const steps: number[] = [];
    expect(await sha256File(new Blob([big]), (p) => steps.push(p))).toBe(await hexOf(big));
    expect(steps.length).toBeGreaterThan(3);
  });
});

describe("ملف صفحة لم يصل", () => {
  it("يعيد المحاولة ثم ينجح", async () => {
    let n = 0;
    const r = await withRetry(async () => { if (++n < 3) throw new TypeError("Failed to fetch dynamically imported module"); return 5; }, 3, 1);
    expect(r).toBe(5);
    expect(isChunkError(new TypeError("Failed to fetch dynamically imported module: /assets/Stats-1.js"))).toBe(true);
    expect(isChunkError(new Error("خطأ آخر"))).toBe(false);
  });
});

describe("الهوية دون اتصال", () => {
  it("تُحفظ وتُمسح، ولا تفتح إلا الميدان والدليل", () => {
    const mem = new Map<string, string>();
    vi.stubGlobal("localStorage", { getItem: (k: string) => mem.get(k) ?? null, setItem: (k: string, v: string) => mem.set(k, v), removeItem: (k: string) => mem.delete(k) });
    saveIdentity({ id: 3, email: "a@b", full_name: "ليلى", totp_enabled: false, access: { roles: [], effective: ["claims.create"] }, preferences: {}, permission_labels: {} } as never);
    const m = loadIdentity();
    expect(m?.full_name).toBe("ليلى");
    expect(m?.offline_identity).toBe(true);
    expect(loadIdentity(Date.now() + 40 * 86400_000)).toBeNull();
    clearIdentity();
    expect(loadIdentity()).toBeNull();
    expect(offlineAllowed("/field")).toBe(true);
    expect(offlineAllowed("/help/s4")).toBe(true);
    expect(offlineAllowed("/rumors")).toBe(false);
  });
});

describe("الاستطلاع والصفحة مخفية", () => {
  it("يتوقف ثم يُحدَّث مرة عند العودة", () => {
    vi.useFakeTimers();
    let state: DocumentVisibilityState = "visible";
    const doc = new EventTarget();
    Object.defineProperty(doc, "visibilityState", { configurable: true, get: () => state });
    vi.stubGlobal("document", doc);
    const document = doc;
    const fn = vi.fn();
    const stop = visibleInterval(fn, 1000);
    expect(fn).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(3000);
    expect(fn).toHaveBeenCalledTimes(4);
    state = "hidden"; document.dispatchEvent(new Event("visibilitychange"));
    vi.advanceTimersByTime(10_000);
    expect(fn).toHaveBeenCalledTimes(4);
    state = "visible"; document.dispatchEvent(new Event("visibilitychange"));
    expect(fn).toHaveBeenCalledTimes(5);
    stop();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });
});
