// قائمة المستخدم في الشريط العلوي: الاسم، «تفضيلاتي»، و«تسجيل الخروج» في مكان يجده الجميع.
// تُركَّب في Shell بجانب زر الوضع (ربطها هناك عند فريق الهيكل).
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useSession } from "../session";
import { installApp, useInstallable } from "../lib/install";
import { DEFAULT_APPEARANCE, type Prefs } from "../api";
import { bigModeChanges } from "./AppBanners";

export function UserMenu() {
  const { me, logout, savePrefs } = useSession();
  const [open, setOpen] = useState(false);
  const installable = useInstallable();
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !box.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", close); };
  }, [open]);
  if (!me) return null;
  const initial = avatarInitial(me.full_name || me.email);
  return (
    <div ref={box} className="user-menu" style={{ position: "relative" }}>
      <button type="button" className="av" aria-haspopup="menu" aria-expanded={open} aria-label={`قائمة الحساب: ${me.full_name || me.email}`} onClick={() => setOpen(!open)} title={me.full_name || me.email}>
        <span aria-hidden="true">{initial.toUpperCase()}</span>
      </button>
      {open && (
        <div role="menu" className="card" style={{ position: "absolute", insetInlineEnd: 0, top: "calc(100% + 4px)", minWidth: 200, zIndex: 50, display: "flex", flexDirection: "column", gap: 4, padding: 8 }}>
          <b>{me.full_name || me.email}</b>
          <span className="mu" dir="ltr" style={{ fontSize: 12 }}>{me.email}</span>
          <Link role="menuitem" className="btn sm" to="/me" onClick={() => setOpen(false)}>تفضيلاتي</Link>
          <Link role="menuitem" className="btn sm" to="/my-day" onClick={() => setOpen(false)}>ماذا فعلتُ اليوم</Link>
          {(() => {
            const big = !!{ ...DEFAULT_APPEARANCE, ...(me.preferences.appearance ?? {}) }.big;
            return <button role="menuitemcheckbox" type="button" className="btn sm" aria-checked={big} data-big-toggle
              onClick={() => savePrefs(bigModeChanges(!big) as unknown as Partial<Prefs>)}>{big ? "✓ واجهة كبيرة وبسيطة (أوقفها)" : "واجهة كبيرة وبسيطة"}</button>;
          })()}
          {installable && <button role="menuitem" type="button" className="btn sm" onClick={() => { setOpen(false); installApp(); }}>ثبّت التطبيق على هذا الجهاز</button>}
          <button role="menuitem" type="button" className="btn sm danger" onClick={() => logout()}>تسجيل الخروج</button>
        </div>
      )}
    </div>
  );
}

/** الحرف في فقاعة الحساب: أول حرف من الاسم الأول دون «ال» («المدير» ← «م»، لا ألف تشبه I) (r1 #15). */
export function avatarInitial(name: string): string {
  const w = (name || "").trim().split(/\s+/)[0] ?? "";
  return (w.length > 3 ? w.replace(/^ال/, "") : w).charAt(0).toUpperCase();
}
