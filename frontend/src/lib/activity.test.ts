import { describe, expect, it, vi } from "vitest";
import { ACTIVE_EVERY_MS, shouldPing, startActivityPings } from "./activity";

describe("activity pings", () => {
  it("pings at most once a minute", () => {
    expect(shouldPing(0, ACTIVE_EVERY_MS - 1)).toBe(false);
    expect(shouldPing(0, ACTIVE_EVERY_MS)).toBe(true);
  });
  it("sends only on real interaction after the interval", () => {
    (globalThis as unknown as { window: EventTarget }).window = new EventTarget();  // بيئة الاختبار بلا متصفح
    vi.useFakeTimers();
    const send = vi.fn(() => Promise.resolve());
    const stop = startActivityPings(send);
    window.dispatchEvent(new Event("keydown"));
    expect(send).not.toHaveBeenCalled();  // الدخول نفسه نشاط حديث
    vi.advanceTimersByTime(ACTIVE_EVERY_MS + 1);
    window.dispatchEvent(new Event("keydown"));
    window.dispatchEvent(new Event("pointerdown"));
    expect(send).toHaveBeenCalledTimes(1);
    stop();
    vi.advanceTimersByTime(ACTIVE_EVERY_MS + 1);
    window.dispatchEvent(new Event("keydown"));
    expect(send).toHaveBeenCalledTimes(1);
    vi.useRealTimers();
  });
});
