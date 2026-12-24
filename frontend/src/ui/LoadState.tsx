// تحميل القوائم والصفحات بثلاث حالات صريحة: يجري التحميل، تعذّر (مع «أعد المحاولة»)، ثم المحتوى أو «لا شيء بعد».
// الخطأ لا يظهر أبدًا كقائمة فارغة. وحماية أزرار الإنشاء من النقر المزدوج (useSubmit).
import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, ONLINE_EVT } from "../api";

export type Phase = "loading" | "error" | "notfound" | "ready";

/** حالة التحميل من قيمها؛ ما حُمّل من قبل يبقى ظاهرًا ولو فشل تحديث لاحق. */
export function phaseOf(s: { data: unknown; error: string | null; loading: boolean; notFound?: boolean }): Phase {
  if (s.notFound) return "notfound";
  if (s.data !== null && s.data !== undefined) return "ready";
  if (s.error) return "error";
  return "loading";
}

/** الخطأ 404 أو 422 على مسار تفاصيل (رقم غير صالح) يعني «غير موجود». */
export function isNotFound(e: unknown): boolean {
  return e instanceof ApiError && (e.status === 404 || e.status === 422);
}

export type Load<T> = {
  data: T | null; error: string | null; loading: boolean; notFound: boolean;
  reload: () => Promise<void>; setData: (d: T | null) => void;
};

/** يحمّل البيانات عند تغيّر deps، ويتجاهل الردود القديمة إن تغيّرت deps في الأثناء. */
export function useLoad<T>(fn: () => Promise<T>, deps: readonly unknown[], opts: { notFound?: boolean; keep?: boolean } = {}): Load<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const seq = useRef(0);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const reload = useCallback(async () => {
    const mine = ++seq.current;
    setLoading(true); setError(null);
    try {
      const d = await fnRef.current();
      if (mine === seq.current) { setData(d); setNotFound(false); }
    } catch (e) {
      if (mine !== seq.current) return;
      if (opts.notFound && isNotFound(e)) setNotFound(true);
      else setError(e instanceof Error ? e.message : "تعذّر التحميل");
    } finally {
      if (mine === seq.current) setLoading(false);
    }
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  // keep: قائمة بمرشّحات تبقى ظاهرة أثناء تحميل نتيجة المرشّح الجديد، فلا تومض «جارٍ التحميل»
  useEffect(() => { if (!opts.keep) setData(null); setNotFound(false); reload(); }, deps); // eslint-disable-line react-hooks/exhaustive-deps
  // عادت الشبكة أو أجاب الخادم بعد انقطاع: ما فشل تحميله يُعاد وحده فورًا، فلا يبقى «تعذّر التحميل» بعد زوال الشريط
  const errRef = useRef(error);
  errRef.current = error;
  useEffect(() => {
    const again = () => { if (errRef.current) void reload(); };
    addEventListener("online", again);
    addEventListener(ONLINE_EVT, again);
    return () => { removeEventListener("online", again); removeEventListener(ONLINE_EVT, again); };
  }, [reload]);
  return { data, error, loading, notFound, reload, setData };
}

/** يعيد fn عند عودة الشبكة أو إجابة الخادم بعد انقطاع (لصفحات تحمّل بنفسها دون useLoad). */
export function useOnReconnect(fn: () => unknown) {
  const ref = useRef(fn);
  ref.current = fn;
  useEffect(() => {
    const again = () => { void ref.current(); };
    addEventListener("online", again);
    addEventListener(ONLINE_EVT, again);
    return () => { removeEventListener("online", again); removeEventListener(ONLINE_EVT, again); };
  }, []);
}

/** «جارٍ التحميل…» قبل أن تجهز البيانات، أو الخطأ وزر «أعد المحاولة». لا شيء حين تجهز بلا خطأ. */
export function LoadState({ l, what }: { l: { data: unknown; error: string | null; loading: boolean; reload: () => unknown; notFound?: boolean }; what?: string }) {
  // الخطأ يظهر ولو بقيت بيانات قديمة على الشاشة، فلا يُظن أن القائمة محدَّثة
  if (l.error) return <LoadError text={`تعذّر تحميل ${what ?? "البيانات"}. ${l.error}`} onRetry={l.reload} />;
  if (phaseOf(l) === "loading") return <div className="mu load-state" role="status" aria-busy="true">جارٍ التحميل…</div>;
  return null;
}

export function LoadError({ text, onRetry }: { text: string; onRetry: () => unknown }) {
  return (
    <div className="msg err load-state" role="alert" style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
      <span style={{ flex: 1, minWidth: 180 }}>{text}</span>
      <button type="button" className="btn sm" onClick={() => onRetry()}>أعد المحاولة</button>
    </div>
  );
}

/** المؤنث من الأسماء التي تُعرض في «غير موجود»: ما ينتهي بتاء مربوطة (القصة، المجموعة، المسودة، الشائعة). */
export const isFem = (what: string) => /ة$/.test(what.trim());

/** صفحة «غير موجود» لتفاصيل لا وجود لها (رقم خاطئ أو حُذف)، مع طريق للعودة. */
export function NotFound({ what, back, backLabel, fem }: { what: string; back: string; backLabel: string; fem?: boolean }) {
  const f = fem ?? isFem(what);
  return (
    <section className="card" aria-label={f ? "غير موجودة" : "غير موجود"} data-notfound>
      <h2>{what} {f ? "غير موجودة" : "غير موجود"}</h2>
      <span className="mu">{f ? "ربما حُذفت" : "ربما حُذف"}، أو أن الرابط غير صحيح.</span>
      <Link className="btn" to={back} style={{ alignSelf: "flex-start" }}>{backLabel}</Link>
    </section>
  );
}

/** صفحة 404 لمسار لا وجود له، بدل تحويل صامت إلى الرئيسية. */
export function PageNotFound() {
  return (
    <section className="card" aria-label="الصفحة غير موجودة" data-notfound>
      <h2>الصفحة غير موجودة</h2>
      <span className="mu">الرابط الذي فتحته لا يقود إلى صفحة في البرنامج.</span>
      <Link className="btn pri" to="/" style={{ alignSelf: "flex-start" }}>إلى الرئيسية</Link>
    </section>
  );
}

/** حارس تنفيذ: لا يبدأ تنفيذ ثانٍ قبل انتهاء الأول (نقر مزدوج، Enter متكرر). */
export function createGuard() {
  let busy = false;
  return {
    get busy() { return busy; },
    async run<T>(fn: () => Promise<T>): Promise<T | undefined> {
      if (busy) return undefined;
      busy = true;
      try { return await fn(); } finally { busy = false; }
    },
  };
}

/** [يجري الإرسال؟، نفّذ]: الزر يُعطَّل أثناء الطلب، والتنفيذ المتكرر يُتجاهل فورًا (قبل أن يُرسم التعطيل). */
export function useSubmit(): [boolean, <T>(fn: () => Promise<T>) => Promise<T | undefined>] {
  const g = useRef(createGuard());
  const [pending, setPending] = useState(false);
  const run = useCallback(async <T,>(fn: () => Promise<T>) => {
    if (g.current.busy) return undefined;
    setPending(true);
    try { return await g.current.run(fn); } finally { setPending(false); }
  }, []);
  return [pending, run];
}

/** انتظار قصير قبل طلب يتبع الكتابة (بحث أثناء الكتابة). */
export const wait = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));
