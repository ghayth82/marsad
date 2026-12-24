// رابط دعوة الصف الذي أرسله المدرّس: لحساب لم يُفعَّل بعد ينتقل إلى صفحة التفعيل، ولغيره «ادخل واقبل الدعوة».
import { useEffect, useState } from "react";

export function JoinInvite() {
  const [s, setS] = useState<{ class_name?: string; activate?: string; login?: boolean; waiting?: boolean; error?: string } | null>(null);
  useEffect(() => {
    const token = new URLSearchParams(window.location.search).get("invite") ?? "";
    fetch(`/api/classroom/join/${encodeURIComponent(token)}`, { headers: { "X-Marsad": "1" } })
      .then(async (r) => (r.ok ? r.json() : { error: (await r.json().catch(() => ({}))).detail ?? "الدعوة غير موجودة." }))
      .then((d) => { if (d.activate) window.location.replace(`/invite?token=${encodeURIComponent(d.activate)}`); else setS(d); },
        () => setS({ error: "تعذّر الوصول إلى الخادم. أعد المحاولة بعد قليل." }));
  }, []);
  return (
    <main dir="rtl" style={{ maxWidth: 560, margin: "64px auto", padding: "0 20px", lineHeight: 1.8, fontFamily: "'Noto Sans Arabic', sans-serif" }}>
      <h1 style={{ fontSize: 22 }}>دعوة إلى صف</h1>
      {!s && <p>نفتح الدعوة…</p>}
      {s?.error && <p role="alert">{s.error}</p>}
      {s?.waiting && <p>دعوتك إلى صف «{s.class_name}» تنتظر موافقة مدير البرنامج على حسابك. افتح الرابط نفسه بعد الموافقة.</p>}
      {s?.login && <>
        <p>دُعيت إلى صف «{s.class_name}». ادخل بحسابك، ثم اقبل الدعوة من «التدريب ← الصفوف».</p>
        <a href="/training/classes" style={{ display: "inline-block", padding: "8px 18px", borderRadius: 8, background: "#0f5c4d", color: "#fff", textDecoration: "none" }}>ادخل واقبل الدعوة</a>
      </>}
    </main>
  );
}
