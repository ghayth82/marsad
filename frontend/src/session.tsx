import { createContext, useRef, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, OFFLINE_EVT, ONLINE_EVT, type Me, type Prefs } from "./api";
import "./lib/install"; // يلتقط عرض «تثبيت التطبيق» من المتصفح مبكرًا

type Ctx = {
  me: Me | null;
  loading: boolean;
  needsSetup: boolean;
  offline: boolean;
  setMe: (m: Me | null) => void;
  refresh: () => Promise<void>;
  savePrefs: (changes: Partial<Prefs>) => Promise<void>;
  logout: () => Promise<void>;
};

const SessionCtx = createContext<Ctx | null>(null);

function mergePrefs(base: Prefs, c: Partial<Prefs>): Prefs {
  return { ...base, ...c, ...(c.appearance ? { appearance: { ...base.appearance, ...c.appearance } } : {}) };
}

/** الخادم لا يُجيب (انقطاع الشبكة أو خطأ 5xx): ليس انتهاء جلسة، فلا تُعرض شاشة الدخول. */
export function isOfflineError(e: unknown): boolean {
  return !(e instanceof ApiError) || e.status === 0 || e.status >= 500;
}

/** مهلة إعادة المحاولة: 3 ثوانٍ ثم تتضاعف حتى 30 ثانية. */
export function retryDelay(attempt: number): number {
  return Math.min(30000, 3000 * 2 ** Math.max(0, attempt));
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const [needsSetup, setNeedsSetup] = useState(false);
  const [offline, setOffline] = useState(false);
  const attempts = useRef(0);

  const refresh = useCallback(async () => {
    try {
      // أولًا: هل في المتصفح جلسة؟ فلا يُطلب /api/me ليرجع 401 (خطأ أحمر في وحدة تحكم المتصفح عند كل بدء)
      const st = await api<{ needs_setup: boolean; signed_in?: boolean }>("/api/setup");
      if (st && st.signed_in === false) { setMe(null); setNeedsSetup(st.needs_setup); setOffline(false); return; }
      setMe(await api<Me>("/api/me"));
      setOffline(false);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        setMe(null); setOffline(false);
        const s = await api<{ needs_setup: boolean }>("/api/setup").catch(() => ({ needs_setup: false }));
        setNeedsSetup(s.needs_setup);
      } else if (isOfflineError(e)) {
        setOffline(true);  // تبقى الجلسة كما هي؛ لا شاشة دخول لأن الخادم لا يُجيب
      } else {
        setOffline(false);
      }
    }
  }, []);

  useEffect(() => {
    refresh().finally(() => setLoading(false));
  }, [refresh]);

  // إعادة المحاولة تلقائيًا ما دام الخادم لا يُجيب
  useEffect(() => {
    if (!offline) { attempts.current = 0; return; }
    const t = setTimeout(() => { attempts.current++; refresh(); }, retryDelay(attempts.current));
    return () => clearTimeout(t);
  }, [offline, refresh, me]);

  const seq = useRef(0);
  const savePrefs = useCallback(async (changes: Partial<Prefs>) => {
    // يظهر التغيير فورًا، ثم يُحفظ على الخادم فيتبع المستخدم إلى أي جهاز.
    // يُرسل المتغيّر وحده (الخادم يدمجه، والمظهر يُدمج حقلًا حقلًا)، فتغييران متتاليان سريعان لا يُلغي ثانيهما الأول.
    setMe((m) => (m ? { ...m, preferences: mergePrefs(m.preferences, changes) } : m));
    const mine = ++seq.current;
    const prefs = await api<Prefs>("/api/me/preferences", { method: "PATCH", body: changes });
    if (mine === seq.current) setMe((m) => (m ? { ...m, preferences: prefs } : m));  // ردّ أقدم لا يغطي اختيارًا أحدث
  }, []);

  const logout = useCallback(async () => {
    await api("/api/auth/logout", { method: "POST" }).catch(() => {});
    setMe(null);
    // صفحة الدخول بعنوانها، ومن جديد: لا يبقى في الذاكرة شيء من عمل الحساب السابق
    window.location.assign("/login");
  }, []);

  const retryNow = useCallback(() => { attempts.current = 0; refresh(); }, [refresh]);
  // أثناء العمل: طلب فشل بانقطاع الشبكة يُظهر الشريط فورًا (لا عند إعادة التحميل فقط)، وعودة الشبكة تعيد المحاولة حالًا
  useEffect(() => {
    const down = () => setOffline(true);
    const up = () => retryNow();
    addEventListener(OFFLINE_EVT, down);
    addEventListener(ONLINE_EVT, up);
    addEventListener("offline", down);
    addEventListener("online", up);
    return () => {
      removeEventListener(OFFLINE_EVT, down); removeEventListener(ONLINE_EVT, up);
      removeEventListener("offline", down); removeEventListener("online", up);
    };
  }, [retryNow]);
  return (
    <SessionCtx.Provider value={{ me, loading, needsSetup, offline, setMe: (m) => { setMe(m); if (m) setNeedsSetup(false); }, refresh, savePrefs, logout }}>
      {offline && <OfflineBanner onRetry={retryNow} />}
      {children}
    </SessionCtx.Provider>
  );
}

export function useSession(): Ctx {
  const c = useContext(SessionCtx);
  if (!c) throw new Error("SessionProvider missing");
  return c;
}

export function useCan() {
  const { me } = useSession();
  return (p: string) => !!me?.access.effective.includes(p);
}

/** شريط ظاهر فوق كل شيء حين لا يُجيب الخادم؛ المستخدم يبقى في مكانه وما كتبه لا يضيع. */
function OfflineBanner({ onRetry }: { onRetry: () => void }) {
  return (
    <div role="alert" className="offline-banner" dir="rtl"
      style={{ position: "fixed", insetInline: 0, top: 0, zIndex: 1000, display: "flex", gap: 12, alignItems: "center", justifyContent: "center",
        flexWrap: "wrap", padding: "10px 16px", background: "#FDF1E1", color: "#5C3500",
        borderBottom: "1px solid #E8D2A6", fontSize: 15, fontFamily: "'Noto Sans Arabic', sans-serif" }}>
      <span>تعذّر الاتصال بالخادم. نحاول مجددًا…</span>
      <button type="button" className="btn sm" onClick={onRetry}
        style={{ font: "inherit", padding: "4px 14px", borderRadius: 8, border: "1px solid #C9A86A", background: "#FFFFFF", color: "#5C3500", cursor: "pointer" }}>أعد المحاولة</button>
    </div>
  );
}
