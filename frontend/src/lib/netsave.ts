// «وفّر البيانات»: الهاتف طلب ذلك (Save-Data) أو المدير شغّل «اتصال محدود». حينها لا تُجلب الصفحات في الخلفية.
type Conn = { saveData?: boolean; effectiveType?: string };

export function saveData(): boolean {
  const c = (navigator as Navigator & { connection?: Conn }).connection;
  if (c?.saveData) return true;
  if (c?.effectiveType && ["slow-2g", "2g", "3g"].includes(c.effectiveType)) return true;
  try { return localStorage.getItem("marsad.metered") === "1"; } catch { return false; }
}

export function setMeteredHint(on: boolean): void {
  try { if (on) localStorage.setItem("marsad.metered", "1"); else localStorage.removeItem("marsad.metered"); } catch { /* لا شيء */ }
}
