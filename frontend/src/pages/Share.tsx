// ما وصل من قائمة «مشاركة» في الهاتف (البرنامج مثبّت تطبيقًا): يُفتح في الإدخال الذكي جاهزًا، والقرار للمستخدم.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { SmartInput } from "../components/SmartInput";
import { countAr, W } from "../lib/i18n";
import { readShared, type Shared } from "../pwa";

export function Share() {
  const [s, setS] = useState<Shared | null | undefined>(undefined);
  const [cur, setCur] = useState(0);  // كل الملفات تبقى في الصفحة؛ يعالجها المستخدم واحدًا بعد الآخر
  const [done, setDone] = useState<number[]>([]);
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
        {s.files.length > 1 && (
          <>
            <p className="mu" style={{ margin: 0 }}>وصل {countAr(s.files.length, W.file)}. اختر ملفًا لتعالجه، ثم انتقل إلى التالي؛ لا يضيع أي منها ما دامت الصفحة مفتوحة.</p>
            <ol className="share-files" style={{ display: "flex", flexWrap: "wrap", gap: 6, listStyle: "none", margin: 0, padding: 0 }}>
              {s.files.map((f, i) => (
                <li key={i}>
                  <button type="button" className={`btn sm${i === cur ? " pri" : ""}`} aria-current={i === cur ? "true" : undefined}
                    onClick={() => { setDone((x) => (x.includes(cur) ? x : [...x, cur])); setCur(i); }}>
                    <bdi>{f.name}</bdi>{done.includes(i) ? " ✓" : ""}</button>
                </li>
              ))}
            </ol>
            {cur < s.files.length - 1 && (
              <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }}
                onClick={() => { setDone((x) => (x.includes(cur) ? x : [...x, cur])); setCur(cur + 1); }}>الملف التالي ←</button>
            )}
          </>
        )}
        <p className="mu">اختر ما تريد فعله به في الأسفل: تسجيله شائعة للتحقق، أو فحص الصورة، أو حفظ الصفحة.</p>
      </section>
      <SmartInput key={cur} initialText={s.files.length ? "" : s.body} initialFile={s.files[cur] ?? null} />
    </>
  );
}
