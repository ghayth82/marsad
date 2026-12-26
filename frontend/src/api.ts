// عميل الخادم: كل الطلبات بنفس الأصل، مع ترويسة الحماية من الطلبات المزوّرة.
import { askPermission, setPermissionSender } from "./ui/PermissionAsk";

export class ApiError extends Error {
  constructor(public status: number, message: string, public data: Record<string, unknown> | null = null) {
    super(message);
  }
}

/** انتهت الجلسة أثناء العمل: تفتح الواجهة نافذة دخول فوق الصفحة نفسها فلا يضيع ما كُتب.
 * مسارات الدخول نفسها مستثناة (خطأ كلمة المرور ليس انتهاء جلسة). */
export function sessionExpired(path: string, reason = "") {
  const p = path.split("?")[0];
  if (p === "/api/me" || p.startsWith("/api/auth/") || p.startsWith("/api/setup") || p.startsWith("/api/invite")) return;
  if (typeof window !== "undefined") window.dispatchEvent(new CustomEvent("marsad:expired", { detail: { path, reason } }));
}

/** الاتصال بالخادم أثناء العمل: أي طلب يفشل بانقطاع الشبكة (أو بوابة لا تصل إلى الخادم) يُظهر شريط «تعذّر الاتصال» فورًا،
 * وأول طلب ينجح بعده يخفيه. لا تُعدّ أخطاء 500 انقطاعًا: الخادم يُجيب. */
export const OFFLINE_EVT = "marsad:offline";
export const ONLINE_EVT = "marsad:online";
let wasOffline = false;
export function netStatus(ok: boolean) {
  if (typeof window === "undefined" || ok !== wasOffline) return;
  wasOffline = !ok;
  window.dispatchEvent(new CustomEvent(ok ? ONLINE_EVT : OFFLINE_EVT));
}
/** هل يدل الرد على أن الخادم لا يُوصَل إليه؟ (0 = الشبكة، 502/504 = البوابة أمام الخادم) */
export const unreachable = (status: number) => status === 0 || status === 502 || status === 504;

/** ضغطتان على زر واحد = طلب واحد: طلب الكتابة المطابق (المسار والجسم) أثناء الأول أو بعده بلحظة يحمل المفتاح نفسه،
 * فيأخذ من الخادم الرد نفسه بدل تنفيذ ثانٍ (ادّعاءان من ضغطة مزدوجة). */
const IDEM_WINDOW = 700;
const idem = new Map<string, { key: string; until: number }>();
export function idempotencyKey(method: string, path: string, body: string | undefined, now = Date.now()): string {
  const sig = `${method} ${path} ${body ?? ""}`;
  for (const [k, v] of idem) if (v.until < now) idem.delete(k);
  const cur = idem.get(sig);
  if (cur) { cur.until = Math.max(cur.until, now + IDEM_WINDOW); return cur.key; }
  const key = `${now.toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
  idem.set(sig, { key, until: now + 60_000 });  // يبقى ما دام الطلب الأول جاريًا (يُقصَّر عند انتهائه)
  return key;
}
function idemDone(method: string, path: string, body: string | undefined) {
  const cur = idem.get(`${method} ${path} ${body ?? ""}`);
  if (cur) cur.until = Date.now() + IDEM_WINDOW;
}

export async function api<T = unknown>(path: string, opts: { method?: string; body?: unknown } = {}, asked = false): Promise<T> {
  let res: Response;
  const method = opts.method ?? "GET";
  const body = opts.body === undefined ? undefined : JSON.stringify(opts.body);
  const write = method !== "GET" && method !== "HEAD";
  try {
    res = await fetch(path, {
      method,
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-Marsad": "1", ...(write ? { "Idempotency-Key": idempotencyKey(method, path, body) } : {}) },
      body,
    });
  } catch {
    if (write) idemDone(method, path, body);
    netStatus(false);
    throw new ApiError(0, "تعذّر الاتصال بالخادم");
  }
  if (write) idemDone(method, path, body);
  netStatus(!unreachable(res.status));
  const data = res.status === 204 ? null : await res.json().catch(() => null);
  if (res.status === 401) sessionExpired(path, typeof data?.detail === "string" ? data.detail : "");
  if (res.status === 409 && data?.permission_request && !asked) {  // «اسأل» في قواعد المساعد: بطاقة الطلب ثم الطلب نفسه مرة واحدة
    const reply = await askPermission(data.permission_request);
    if (reply === "once" || reply === "always") { idem.delete(`${method} ${path} ${body ?? ""}`); return api<T>(path, opts, true); }
    if (reply === "reject") throw new ApiError(409, "رفضتَ طلب المساعد، فلم يُنفَّذ شيء.", data);
  }
  if (!res.ok) {
    const d = data?.detail;
    const msg = typeof d === "string" ? d : Array.isArray(d) ? "قيمة غير صحيحة في الحقول"
      : res.status >= 500 ? `حدث خطأ داخلي في الخادم (${res.status}). سُجّل في سجل الخادم.`
      : `تعذّر تنفيذ الطلب (${res.status})`;
    throw new ApiError(res.status, msg, data && typeof data === "object" ? data : null);
  }
  return data as T;
}

setPermissionSender(async (req, reply) => {
  await api("/api/assistant/permissions/answer", { method: "POST", body: { action: req.action, resource: req.resource, reply, context: req.context, agent: req.agent } });
});

export type Appearance = {
  font: "noto" | "naskh" | "plex" | "readex";
  leading: "normal" | "comfy" | "wide";
  read_scale: number;
  read_width: "narrow" | "medium" | "full";
  accent: "teal" | "blue" | "indigo" | "purple" | "graphite";
  contrast: boolean;
  density: "comfortable" | "compact";
  hints: boolean;
  easy?: boolean;  // «العربية الميسّرة»: تلميحات أقصر، و«تفاصيل فنية» مخفية في كل البرنامج
  big?: boolean;  // «واجهة كبيرة وبسيطة»: أزرار أكبر واللوحات الثانوية مطوية
  blur_graphic?: boolean;  // «اعرض الصور القاسية مموّهة دائمًا» (K5)
  break_minutes?: number;  // تذكير «خذ استراحة» مع المحتوى القاسي (0 = متوقف)
};

export const DEFAULT_APPEARANCE: Appearance = { font: "noto", leading: "comfy", read_scale: 1, read_width: "medium", accent: "teal", contrast: false, density: "comfortable", hints: true, easy: false };

export type Prefs = {
  pattern: "a" | "b" | "c";
  theme: "light" | "dark" | "system";
  language: "ar" | "en";
  font_scale: number;
  appearance: Appearance;
  tour_done: boolean;
  first_check_done?: boolean;  // أكمل «أول تحقق في 5 دقائق»
  guided?: boolean;  // «أفضّل الخطوات المرقّمة»: بطاقات الرئيسية تفتح «وضع المهمة»
  dashboard: string[];
  view_as_role: string | null;
  follows: Record<string, string[]>;
  saved_filters: unknown[];
  engines: Record<string, string>;
  alerts: { channels: string[]; urgent_only: boolean; quiet_hours: [number, number] | null };
};

export type RoleAccess = { key: string; name_ar: string; expires_at: string | null; active: boolean; permissions: string[] };
export type Override = { permission: string; effect: "grant" | "deny"; expires_at: string | null; active: boolean };
export type Access = { roles: RoleAccess[]; overrides: Override[]; effective: string[];
  features_off?: string[]; features_hidden?: string[] };  // «الإدارة ← المزايا» (E5): المطفأ ومساراته

export type Me = {
  id: number;
  email: string;
  full_name: string;
  totp_enabled: boolean;
  totp_required?: boolean; // سياسة المدير: التحقق بخطوتين إلزامي لدوره
  access: Access;
  preferences: Prefs;
  permission_labels: Record<string, string>;
  offline_identity?: boolean; // هوية محفوظة على الجهاز (دون اتصال): «التقط من الميدان» والدليل فقط
};

/** رفع نموذج (ملفات) بالترويسة نفسها؛ المتصفح يضع حدود multipart بنفسه. */
export async function apiForm<T = unknown>(path: string, form: FormData): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, { method: "POST", credentials: "same-origin", headers: { "X-Marsad": "1" }, body: form });
  } catch {
    netStatus(false);
    throw new ApiError(0, "تعذّر الاتصال بالخادم. تأكد من الاتصال ثم أعد رفع الملف.");
  }
  netStatus(!unreachable(res.status));
  const data = await res.json().catch(() => null);
  if (res.status === 401) sessionExpired(path, typeof data?.detail === "string" ? data.detail : "");
  if (!res.ok) {
    const d = data?.detail;
    throw new ApiError(res.status, typeof d === "string" ? d : "تعذّر رفع الملف");
  }
  return data as T;
}
