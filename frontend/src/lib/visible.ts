// الاستطلاع الدوري يتوقف حين تكون الصفحة مخفية (تبويب في الخلفية، نافذة مخفية في الأيقونة بجانب الساعة، هاتف مقفل)،
// ويُحدَّث مرة واحدة حين تعود: بطارية الهاتف وباقته لا تُستهلكان على صفحة لا يراها أحد.
import { useEffect, useRef } from "react";

export function isVisible(): boolean {
  return typeof document === "undefined" || document.visibilityState !== "hidden";
}

/** يشغّل fn كل ms ما دامت الصفحة ظاهرة. immediate: مرة عند البدء أيضًا. يعيد دالة الإيقاف. */
export function visibleInterval(fn: () => void, ms: number, immediate = true): () => void {
  let t: ReturnType<typeof setInterval> | null = null;
  const start = () => { if (t === null) t = setInterval(() => { if (isVisible()) fn(); }, ms); };
  const stop = () => { if (t !== null) { clearInterval(t); t = null; } };
  const onVis = () => { if (isVisible()) { fn(); start(); } else stop(); };
  if (immediate) fn();
  if (isVisible()) start();
  document.addEventListener("visibilitychange", onVis);
  return () => { stop(); document.removeEventListener("visibilitychange", onVis); };
}

/** الشكل نفسه خطّافًا: useVisibleInterval(load, 20000, [deps]). */
export function useVisibleInterval(fn: () => void, ms: number, deps: unknown[] = [], immediate = true): void {
  const ref = useRef(fn);
  ref.current = fn;
  useEffect(() => visibleInterval(() => ref.current(), ms, immediate), [ms, ...deps]); // eslint-disable-line react-hooks/exhaustive-deps
}
