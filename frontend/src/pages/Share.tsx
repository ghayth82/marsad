// ما وصل من قائمة «مشاركة» في الهاتف (البرنامج مثبّت تطبيقًا): يُفتح في الإدخال الذكي جاهزًا، والقرار للمستخدم.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { SmartInput } from "../components/SmartInput";
import { readShared, type Shared } from "../pwa";

export function Share() {
  const [s, setS] = useState<Shared | null | undefined>(undefined);
  const noSw = new URLSearchParams(location.search).has("nosw");
  useEffect(() => { readShared().then(setS).catch(() => setS(null)); }, []);
  if (s === undefined) return <section className="card"><span className="mu" role="status">نقرأ ما وصل…</span></section>;
  if (!s) return (
    <section className="card">
      <h2>أرسل إلى المرصد</h2>
      <p>{noSw ? "وصلت المشاركة قبل أن يجهز التطبيق على هذا الجهاز، فلم نستطع قراءتها. شارك المادة مرة أخرى الآن." : "لا شيء وصل من المشاركة. من أي تطبيق في الهاتف: «مشاركة» ← «مرصد التحقق»."}</p>
      <Link className="btn" to="/">إلى الرئيسية</Link>
    </section>
  );
  return (
    <>
      <section className="card" aria-label="ما وصل">
        <h2>وصل من المشاركة</h2>
        {s.title && <p style={{ margin: 0 }}><b>{s.title}</b></p>}
        {s.files.length > 1 && <p className="mu">وصلت {s.files.length} ملفات؛ نبدأ بالأول «{s.files[0].name}». أرسل الباقي واحدًا واحدًا.</p>}
        <p className="mu">اختر ما تريد فعله به في الأسفل: تسجيله شائعة للتحقق، أو فحص الصورة، أو حفظ الصفحة.</p>
      </section>
      <SmartInput initialText={s.files.length ? "" : s.body} initialFile={s.files[0] ?? null} />
    </>
  );
}
