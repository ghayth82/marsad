// «ثبّت التطبيق»: المتصفح (Chrome وEdge على أندرويد والحاسوب) يعرض التثبيت حين يراه ممكنًا عبر beforeinstallprompt.
// نحفظ الحدث عند وصوله (قد يصل قبل ظهور أي زر)، ويظهر الزر في قائمة المستخدم والدليل ما دام متاحًا.
import { useEffect, useState } from "react";

type Prompt = Event & { prompt: () => Promise<void>; userChoice: Promise<{ outcome: "accepted" | "dismissed" }> };
let deferred: Prompt | null = null;
const EVT = "marsad:installable";

if (typeof window !== "undefined") {
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault(); // لا شريط آلي مفاجئ: المستخدم يثبّت حين يختار
    deferred = e as Prompt;
    window.dispatchEvent(new CustomEvent(EVT));
  });
  window.addEventListener("appinstalled", () => { deferred = null; window.dispatchEvent(new CustomEvent(EVT)); });
}

export function canInstall(): boolean {
  return !!deferred;
}

/** يفتح نافذة التثبيت من المتصفح. يعيد true إن ثبّته المستخدم. */
export async function installApp(): Promise<boolean> {
  const d = deferred;
  if (!d) return false;
  await d.prompt();
  const r = await d.userChoice.catch(() => ({ outcome: "dismissed" as const }));
  if (r.outcome === "accepted") { deferred = null; window.dispatchEvent(new CustomEvent(EVT)); }
  return r.outcome === "accepted";
}

export function useInstallable(): boolean {
  const [ok, setOk] = useState(canInstall());
  useEffect(() => {
    const on = () => setOk(canInstall());
    window.addEventListener(EVT, on);
    return () => window.removeEventListener(EVT, on);
  }, []);
  return ok;
}
