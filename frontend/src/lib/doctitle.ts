// عنوان اللسان يسمّي ما فيه: «شائعة #12: الحكومة تقرر تعطيل… · مرصد التحقق» (لا «الشائعة» في كل لسان).
import { useEffect } from "react";

/** «شائعة #12: نص…» مقصوصًا عند نحو 50 حرفًا على حد كلمة. */
export function docTitle(kind: string, id: number | string, text: string, max = 50): string {
  const t = (text || "").replace(/\s+/g, " ").trim();
  let short = t;
  if (t.length > max) {
    const cut = t.slice(0, max);
    const sp = cut.lastIndexOf(" ");
    short = (sp > max * 0.6 ? cut.slice(0, sp) : cut) + "…";
  }
  return `${kind} #${id}${short ? `: ${short}` : ""}`;
}

/** يضع عنوان اللسان بعد تحميل الصفحة؛ يعيده الغلاف (Shell) حين يُنتقل إلى قسم آخر. */
export function useDocTitle(title: string | null | undefined) {
  useEffect(() => {
    if (title) document.title = `${title} · مرصد التحقق`;
  }, [title]);
}
