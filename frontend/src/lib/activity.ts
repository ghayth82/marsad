// نشاط المستخدم الفعلي (كتابة، ضغط، تمرير) يُبلَّغ للخادم مرة كل دقيقة على الأكثر، فلا تنتهي جلسته لعدم النشاط
// ما دام يعمل. الطلبات الدورية في الخلفية (الإشعارات، الحضور) لا تُحسب نشاطًا: الصفحة المفتوحة وحدها لا تُبقي الجلسة.
import { api } from "../api";

export const ACTIVE_EVERY_MS = 60_000;

/** هل حان إبلاغ الخادم؟ (آخر إبلاغ قبل دقيقة أو أكثر) */
export function shouldPing(lastPing: number, now: number, every = ACTIVE_EVERY_MS): boolean {
  return now - lastPing >= every;
}

export function startActivityPings(send: () => Promise<unknown> = () => api("/api/auth/active", { method: "POST" })): () => void {
  if (typeof window === "undefined") return () => {};
  let last = Date.now();  // الدخول نفسه نشاط
  const on = () => {
    const now = Date.now();
    if (!shouldPing(last, now)) return;
    last = now;
    send().catch(() => {});
  };
  const evts = ["keydown", "pointerdown", "wheel", "touchstart"] as const;
  evts.forEach((e) => window.addEventListener(e, on, { passive: true, capture: true }));
  return () => evts.forEach((e) => window.removeEventListener(e, on, { capture: true }));
}
