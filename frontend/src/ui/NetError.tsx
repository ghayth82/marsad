// خطأ انقطاع الاتصال لا يبقى بعد عودته: يتحول إلى «عاد الاتصال» مع زر «أعد الإرسال» إن أمكن، فلا يظن أحد أن الحفظ فشل الآن.
import { useEffect, useState } from "react";
import { ONLINE_EVT } from "../api";

export const isNetError = (t: string | null | undefined) => !!t && /^تعذّر الاتصال بال(خادم|برنامج)/.test(t);

/** يعيد true بعد عودة الاتصال ما دام الخطأ نفسه (بالمرجع key) معروضًا. */
export function useRecovered(key: unknown, text: string | null | undefined): boolean {
  const [rec, setRec] = useState<unknown>(null);
  useEffect(() => {
    if (!isNetError(text)) return;
    const on = () => setRec(key);
    addEventListener(ONLINE_EVT, on);
    addEventListener("online", on);
    return () => { removeEventListener(ONLINE_EVT, on); removeEventListener("online", on); };
  }, [key, text]);
  return rec === key && isNetError(text);
}

/** رسالة خطأ تعرف انقطاع الاتصال: بعد عودته تقول ذلك وتعرض «أعد الإرسال». */
export function NetAwareError({ text, onRetry, onClear }: { text: string; onRetry?: () => void; onClear?: () => void }) {
  const back = useRecovered(text, text);
  if (!text) return null;
  if (back) return (
    <div className="msg ok" role="status" data-net-back>
      عاد الاتصال. ما كتبته باقٍ.{" "}
      {onRetry ? <button type="button" className="btn sm" onClick={() => { onClear?.(); onRetry(); }}>أعد الإرسال</button>
        : <span>اضغط الزر مرة أخرى للحفظ.</span>}
    </div>);
  return <div className="msg err" role="alert">{text}</div>;
}
