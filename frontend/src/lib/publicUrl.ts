// «عنوان الصفحات العامة» (r5 B11): رموز QR والروابط العامة تُبنى منه، لا من عنوان البرنامج الذي يفتحه الصحفي
// (على نسخة الجهاز يكون 127.0.0.1 فلا يفتحه أحد من هاتفه).
import { useEffect, useState } from "react";
import { api } from "../api";

export type PublicBase = { base: string; warning: string };
let cache: Promise<PublicBase> | null = null;

export function loadPublicBase(force = false): Promise<PublicBase> {
  if (!cache || force) {
    cache = api<{ public_base?: string; public_base_warning?: string }>("/api/admin/public-pages")
      .then((s) => ({ base: (s.public_base || "").replace(/\/$/, ""), warning: s.public_base_warning || "" }))
      .catch(() => ({ base: "", warning: "" }));
  }
  return cache;
}

/** رابط كامل لصفحة عامة: من العنوان العام إن كُتب، وإلا من عنوان البرنامج (مع تنبيه). */
export function publicUrl(path: string, base: string): string {
  return `${base || (typeof location !== "undefined" ? location.origin : "")}${path}`;
}

/** هل العنوان داخلي (الجهاز نفسه أو شبكة خاصة)، فلا يفتحه الجمهور؟ */
export function internalHost(url: string): boolean {
  let h = "";
  try { h = new URL(url).hostname.toLowerCase(); } catch { return true; }
  if (!h || h === "localhost" || h === "0.0.0.0" || !h.includes(".") || /\.(local|lan|internal|home)$/.test(h)) return true;
  if (/^127\.|^10\.|^192\.168\.|^169\.254\./.test(h) || /^172\.(1[6-9]|2\d|3[01])\./.test(h)) return true;
  return h === "::1" || h.startsWith("[");
}

export function usePublicBase(): PublicBase & { url: (path: string) => string; internal: (path: string) => boolean } {
  const [b, setB] = useState<PublicBase>({ base: "", warning: "" });
  useEffect(() => { let on = true; loadPublicBase().then((x) => on && setB(x)); return () => { on = false; }; }, []);
  return { ...b, url: (p) => publicUrl(p, b.base), internal: (p) => internalHost(publicUrl(p, b.base)) };
}

export const INTERNAL_WARNING = "هذا الرابط على عنوان داخلي (جهازك أو شبكة المكتب)، فلن يفتحه الجمهور من هواتفهم. "
  + "يكتب المدير «عنوان الصفحات العامة» في «الإدارة ← الصفحات العامة والطقس».";
