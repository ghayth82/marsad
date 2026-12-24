// انتهت الجلسة أثناء العمل: نافذة دخول فوق الصفحة نفسها، فيبقى النص المكتوب والصفحة كما هما.
// بعد الدخول يُعاد الطلب يدويًا (زر الحفظ مثلًا)؛ لا نعيده تلقائيًا كي لا يُنفَّذ شيء مرتين.
import { PasswordInput } from "../ui/PasswordInput";
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { useSession } from "../session";
import { Frame } from "./Frame";

export function SessionExpired() {
  const { me } = useSession();
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ email: "", password: "", totp: "" });
  const [needTotp, setNeedTotp] = useState(false);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [idle, setIdle] = useState(false);
  const first = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const on = (e: Event) => { setOpen(true); setErr(""); setIdle(/عدم النشاط/.test(((e as CustomEvent).detail?.reason as string) || "")); };
    window.addEventListener("marsad:expired", on);
    return () => window.removeEventListener("marsad:expired", on);
  }, []);
  useEffect(() => { if (open) { setF((x) => ({ ...x, email: x.email || me?.email || "" })); setTimeout(() => first.current?.focus(), 0); } }, [open, me?.email]);
  if (!open) return null;
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr("");
    try {
      const who = await api<{ id: number }>("/api/auth/login", { method: "POST", body: { email: f.email, password: f.password, totp: f.totp || null } });
      if (me && who.id !== me.id) { window.location.reload(); return; }  // حساب آخر: الصفحة من جديد بصلاحياته
      setOpen(false); setF({ email: f.email, password: "", totp: "" });
    } catch (x) {
      const m = (x as Error).message;
      if (/رمز|التحقق الثنائي|totp/i.test(m)) setNeedTotp(true);
      setErr(m);
    } finally { setBusy(false); }
  };
  // خارج الإطار الرئيسي: نلبسه ألوان المستخدم ونمطه كي يظهر كبقية البرنامج
  return (
    <Frame prefs={me?.preferences ?? { pattern: "c", theme: "system", language: "ar", font_scale: 1 }}>
    <style>{".app:has(> .session-expired){min-height:0}"}</style>
    <div className="modal-back session-expired" role="dialog" aria-modal="true" aria-labelledby="exp-h"
      style={{ position: "fixed", inset: 0, background: "rgba(0,0,0,.45)", display: "grid", placeItems: "center", zIndex: 1000, padding: 16 }}>
      <form className="card" onSubmit={submit} style={{ maxWidth: 420, width: "100%", display: "flex", flexDirection: "column", gap: 10 }}>
        <h2 id="exp-h" style={{ margin: 0 }}>{idle ? "انتهت جلستك لعدم النشاط" : "انتهت جلستك"}</h2>
        {idle && <span className="mu">لحماية حسابك على جهاز قد يستعمله غيرك، تنتهي الجلسة بعد مدة دون كتابة أو ضغط (يحددها المدير).</span>}
        <span className="mu">ادخل من جديد لتكمل. ما كتبته في الصفحة باقٍ كما هو؛ بعد الدخول أعد الضغط على الزر الذي كنت تستعمله.</span>
        <label className="fld">البريد<input ref={first} className="inp" dir="ltr" type="email" autoComplete="username" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} required /></label>
        <label className="fld">كلمة المرور<PasswordInput className="inp" autoComplete="current-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required /></label>
        {needTotp && <label className="fld">رمز التحقق الثنائي<input className="inp" dir="ltr" inputMode="numeric" value={f.totp} onChange={(e) => setF({ ...f, totp: e.target.value })} /></label>}
        {err && <div className="msg err" role="alert">{err}</div>}
        <div style={{ display: "flex", gap: 8 }}>
          <button className="btn pri" disabled={busy || !f.email || !f.password}>{busy ? "يدخل…" : "ادخل وأكمل"}</button>
          <a className="btn" href="/login">صفحة الدخول</a>
        </div>
      </form>
    </div>
    </Frame>
  );
}
