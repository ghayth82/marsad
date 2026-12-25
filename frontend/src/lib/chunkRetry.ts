// ملف صفحة لم يصل (اتصال 3G انقطع لحظة، أو تحديث الخادم أثناء فتح التبويب فتغيّرت أسماء الملفات): لا شاشة بيضاء.
// lazyRetry يعيد المحاولة مرتين بمهلة، ثم يرمي الخطأ لحدود الأخطاء (ErrorBoundary) فتظهر «أعد المحاولة».
// vite:preloadError (ملف مسبق التحميل غاب بعد تحديث): تُعاد الصفحة مرة واحدة فقط (علامة في الجلسة).
const FLAG = "marsad.reloaded-for-chunk";

export async function withRetry<T>(load: () => Promise<T>, tries = 3, delay = 800): Promise<T> {
  let last: unknown;
  for (let i = 0; i < tries; i++) {
    try {
      return await load();
    } catch (e) {
      last = e;
      if (i < tries - 1) await new Promise((r) => setTimeout(r, delay * (i + 1)));
    }
  }
  throw last;
}

export function isChunkError(e: unknown): boolean {
  const m = String((e as Error)?.message ?? e);
  return /dynamically imported module|Importing a module script failed|Failed to fetch|error loading dynamically|ChunkLoadError|Unable to preload/i.test(m);
}

/** مرة واحدة في الجلسة: تُعاد الصفحة لتأخذ أسماء الملفات الجديدة. */
export function reloadOnce(): boolean {
  try {
    if (sessionStorage.getItem(FLAG)) return false;
    sessionStorage.setItem(FLAG, String(Date.now()));
  } catch { return false; }
  location.reload();
  return true;
}

export function installPreloadRecovery(): void {
  window.addEventListener("vite:preloadError", (ev) => {
    if (reloadOnce()) ev.preventDefault();
  });
  // صفحة فُتحت بنجاح: تُمسح العلامة بعد قليل فتُتاح إعادة أخرى عند تحديث لاحق
  setTimeout(() => { try { sessionStorage.removeItem(FLAG); } catch { /* لا شيء */ } }, 30_000);
}
