// التطبيق على الهاتف: تسجيل عامل الخدمة (واجهة تعمل دون شبكة فقط، لا بيانات)، وقراءة ما وصل من «مشاركة».
export const SHARE_CACHE = "marsad-share";

export function registerServiceWorker(): void {
  if (!("serviceWorker" in navigator)) return;
  if (document.querySelector('script[src*="/src/main.tsx"]')) return; // خادم التطوير: لا عامل خدمة
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
  if (location.protocol !== "https:" && !local) return; // المتصفح لا يسمح به على http إلا محليًا
  window.addEventListener("load", () => { navigator.serviceWorker.register("/sw.js").catch(() => {}); });
}

export type Shared = { title: string; text: string; url: string; body: string; files: File[] };

/** يجمع العنوان والنص والرابط دون تكرار (تطبيقات كثيرة تضع الرابط داخل النص أيضًا). */
export function sharedBody(title: string, text: string, url: string): string {
  const parts: string[] = [];
  for (const p of [text, url]) {
    const t = (p || "").trim();
    if (t && !parts.some((x) => x.includes(t))) parts.push(t);
  }
  if (!parts.length && title.trim()) parts.push(title.trim());
  return parts.join("\n");
}

/** ما حفظه عامل الخدمة من المشاركة، مرة واحدة: يُمسح بعد قراءته. */
export async function readShared(): Promise<Shared | null> {
  if (!("caches" in window)) return null;
  const c = await caches.open(SHARE_CACHE);
  const r = await c.match("/__share/data");
  if (!r) return null;
  const d = (await r.json()) as { title?: string; text?: string; url?: string; files?: { name: string; type: string }[] };
  const files: File[] = [];
  for (let i = 0; i < (d.files ?? []).length; i++) {
    const fr = await c.match(`/__share/file/${i}`);
    if (fr) files.push(new File([await fr.blob()], d.files![i].name || `ملف-${i + 1}`, { type: d.files![i].type }));
  }
  for (const k of await c.keys()) await c.delete(k);
  const title = d.title ?? "", text = d.text ?? "", url = d.url ?? "";
  return { title, text, url, body: sharedBody(title, text, url), files };
}
