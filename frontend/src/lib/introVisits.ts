// سطر تعريف الصفحة يظهر في أول ثلاث زيارات لكل صفحة، ثم يختفي ويبقى خلف «؟» (r2 P2-6):
// لا تأكل الأشرطة الشاشة الأولى على الهاتف. الزيارة تُعدّ مرة واحدة في كل جلسة.
export const INTRO_VISITS = 3;

type Store = Pick<Storage, "getItem" | "setItem">;

export function introVisible(path: string, local: Store | null = safe(() => localStorage), session: Store | null = safe(() => sessionStorage)): boolean {
  if (!local || !session) return true;
  const sk = `marsad.intro.s:${path}`;
  try {
    const seen = session.getItem(sk);
    if (seen !== null) return seen === "1";
    const lk = `marsad.intro.n:${path}`;
    const n = (Number(local.getItem(lk)) || 0) + 1;
    local.setItem(lk, String(n));
    const show = n <= INTRO_VISITS;
    session.setItem(sk, show ? "1" : "0");
    return show;
  } catch { return true; }
}

/** إخفاء شريط حتى الجلسة القادمة (شريط «أكمل الإعداد»). */
export function bannerHidden(key: string): boolean {
  try { return sessionStorage.getItem(`marsad.banner.hide:${key}`) === "1"; } catch { return false; }
}
export function hideBanner(key: string): void {
  try { sessionStorage.setItem(`marsad.banner.hide:${key}`, "1"); } catch { /* لا تخزين */ }
}

function safe<T>(f: () => T): T | null { try { return f(); } catch { return null; } }
