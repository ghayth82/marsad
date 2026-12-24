// الجهاز اللمسي (هاتف أو لوح بلا فأرة): لا نذكر اختصارات لوحة المفاتيح مثل Ctrl+V.
export function isTouchOnly(): boolean {
  try {
    return !!window.matchMedia?.("(pointer: coarse)").matches && !window.matchMedia?.("(any-pointer: fine)").matches;
  } catch {
    return false;
  }
}

/** يحذف «(Ctrl+V)» و«بـ Ctrl+V» من النص على الجهاز اللمسي. */
export function withoutShortcut(text: string, touch = isTouchOnly()): string {
  if (!touch) return text;
  return text.replace(/\s*\(Ctrl\+V\)/g, "").replace(/\s*بـ\s*Ctrl\+V/g, "").replace(/\s{2,}/g, " ");
}
