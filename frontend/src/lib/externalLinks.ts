// نسخة ويندوز: نافذة البرنامج لا تفتح «تبويبًا جديدًا» وحدها، فكان الضغط على رابط خارجي (Google Lens، موقع مصدر…)
// لا يفعل شيئًا. هنا تُفتح الروابط الخارجية و«تبويب جديد» في المتصفح الافتراضي عبر أمر البرنامج open_external.
// في المتصفح العادي لا يتغيّر شيء.

type Bridge = { core: { invoke: (cmd: string, args?: Record<string, unknown>) => Promise<unknown> } };

const bridge = (): Bridge | undefined => (window as unknown as { __TAURI__?: Bridge }).__TAURI__;

/** هل يُفتح هذا الرابط خارج النافذة؟ رابط http(s) من موقع آخر، أو أي رابط طُلب له تبويب جديد. */
export function isExternal(href: string, target: string | null, here: string = window.location.href): boolean {
  let u: URL;
  try {
    u = new URL(href, here);
  } catch {
    return false;
  }
  if (u.protocol !== "http:" && u.protocol !== "https:") return false;
  return u.origin !== new URL(here).origin || target === "_blank";
}

export function openExternal(url: string): boolean {
  const b = bridge();
  if (!b) return false;
  void b.core.invoke("open_external", { url: new URL(url, window.location.href).href }).catch(() => undefined);
  return true;
}

export function installExternalLinks(): void {
  const b = bridge();
  if (!b) return;
  document.addEventListener("click", (e) => {
    if (e.defaultPrevented || e.button !== 0) return;
    const a = (e.target as Element | null)?.closest?.("a[href]") as HTMLAnchorElement | null;
    if (!a || a.hasAttribute("download")) return;
    const href = a.getAttribute("href") || "";
    if (!isExternal(href, a.getAttribute("target"))) return;
    e.preventDefault();
    openExternal(a.href);
  }, true);
  const original = window.open.bind(window);
  window.open = ((url?: string | URL, target?: string, features?: string) => {
    if (url && isExternal(String(url), target ?? "_blank") && openExternal(String(url))) return null;
    return original(url, target, features);
  }) as typeof window.open;
}
