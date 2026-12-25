// هوية الحساب على هذا الجهاز للعمل دون اتصال: الاسم والصلاحيات والتفضيلات فقط، لا صفوف بيانات.
// تُحفظ بعد كل /api/me ناجح، وتُمسح عند الخروج أو انتهاء الجلسة. دون اتصال تفتح الواجهة «التقط من الميدان» والدليل
// والمسودات على الجهاز؛ وكل ما عداها «يحتاج اتصالًا». الخادم يبقى الحَكَم: الرفع يحتاج جلسة الدخول الحقيقية.
import type { Me } from "../api";

const KEY = "marsad.offline-identity";
const MAX_AGE_DAYS = 30;

/** الصفحات التي تعمل دون اتصال. */
export const OFFLINE_PATHS = ["/field", "/help", "/me"];

export function offlineAllowed(pathname: string): boolean {
  return OFFLINE_PATHS.some((p) => pathname === p || pathname.startsWith(p + "/"));
}

export function saveIdentity(me: Me): void {
  try {
    const keep = { id: me.id, full_name: me.full_name, email: me.email, totp_enabled: me.totp_enabled, access: me.access, preferences: me.preferences,
      permission_labels: me.permission_labels, saved_at: Date.now() };
    localStorage.setItem(KEY, JSON.stringify(keep));
  } catch { /* تصفح خاص أو مساحة ممتلئة: لا وضع دون اتصال */ }
}

export function loadIdentity(now = Date.now()): Me | null {
  try {
    const raw = localStorage.getItem(KEY);
    if (!raw) return null;
    const d = JSON.parse(raw) as Me & { saved_at?: number };
    if (!d.saved_at || now - d.saved_at > MAX_AGE_DAYS * 86400_000) return null;
    return { ...d, offline_identity: true } as Me;
  } catch {
    return null;
  }
}

export function clearIdentity(): void {
  try { localStorage.removeItem(KEY); } catch { /* لا شيء */ }
}
