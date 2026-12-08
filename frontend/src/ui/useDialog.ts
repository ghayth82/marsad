// نافذة حوار يسهل استعمالها بلوحة المفاتيح: Esc يغلق، Tab يدور داخلها، والتركيز يعود إلى ما كان عليه قبل فتحها.
import { useEffect, useRef } from "react";

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** الموضع التالي للتركيز داخل الحوار: يدور من الأخير إلى الأول ومن الأول إلى الأخير. -1 حين لا شيء يُركَّز. */
export function nextFocus(current: number, count: number, back: boolean): number {
  if (count <= 0) return -1;
  if (current < 0) return back ? count - 1 : 0;
  return back ? (current - 1 + count) % count : (current + 1) % count;
}

export function useDialog<T extends HTMLElement>(onEscape: () => void) {
  const ref = useRef<T>(null);
  const esc = useRef(onEscape);
  esc.current = onEscape;
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    const box = ref.current;
    const items = () => Array.from(box?.querySelectorAll<HTMLElement>(FOCUSABLE) ?? []);
    if (box && !box.contains(document.activeElement)) (items()[0] ?? box).focus();
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); esc.current(); return; }
      if (e.key !== "Tab" || !box) return;
      const list = items();
      const at = list.indexOf(document.activeElement as HTMLElement);
      const n = nextFocus(at, list.length, e.shiftKey);
      if (n < 0) return;
      // خارج الحدين فقط نتدخل؛ ما بينهما يتركه المتصفح يتنقل طبيعيًا
      if (at < 0 || (e.shiftKey ? at === 0 : at === list.length - 1)) { e.preventDefault(); list[n].focus(); }
    };
    document.addEventListener("keydown", key, true);
    return () => {
      document.removeEventListener("keydown", key, true);
      if (before && document.contains(before)) before.focus();
    };
  }, []);
  return ref;
}
