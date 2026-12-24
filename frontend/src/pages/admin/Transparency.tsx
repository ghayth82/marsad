// «صفحة الشفافية»: منهجية الجهة وتعريف الأحكام وسياسة التصحيح والشكاوى وعدم الانحياز والتمويل والملكية والتواصل،
// تُكتب هنا وتُصدَّر Word أو HTML لموقع الجهة نفسه. لا تقييمات ولا أسماء مواقع إخبارية فيها. ومعها اسم الجهة ورابطها في ClaimReview.
import { useEffect, useState } from "react";
import { api } from "../../api";
import { ExportMenu } from "../../components/ExportMenu";
import { LoadState, useLoad, useSubmit } from "../../ui/LoadState";

type Field = { key: string; label: string; value: string };
type T = { fields: Field[]; org: string; glossary: { term: string; kind: string; definition: string; example: string }[]; can_edit: boolean };

export function Transparency() {
  const l = useLoad(() => api<T>("/api/transparency"), []);
  const [vals, setVals] = useState<Record<string, string>>({});
  const [author, setAuthor] = useState({ name: "", url: "" });
  const [msg, setMsg] = useState<{ k: string; t: string } | null>(null);
  const [busy, submit] = useSubmit();
  useEffect(() => { if (l.data) setVals(Object.fromEntries(l.data.fields.map((f) => [f.key, f.value]))); }, [l.data]);
  useEffect(() => { api<{ name: string; url: string }>("/api/claims/claimreview-author").then((a) => setAuthor({ name: a.name, url: a.url })).catch(() => {}); }, []);
  if (!l.data) return <LoadState l={l} what="صفحة الشفافية" />;
  const t = l.data;
  const save = () => submit(async () => {
    setMsg(null);
    try { await api("/api/transparency", { method: "PUT", body: vals }); setMsg({ k: "ok", t: "حُفظت صفحة الشفافية." }); await l.reload(); }
    catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  });
  const saveAuthor = () => submit(async () => {
    setMsg(null);
    try { await api("/api/claims/claimreview-author", { method: "PUT", body: author }); setMsg({ k: "ok", t: "حُفظ اسم الجهة ورابطها في ClaimReview." }); }
    catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  });
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }} data-transparency>
      <section className="card">
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <h2 style={{ flex: 1 }}>صفحة الشفافية — {t.org}</h2>
          <ExportMenu href="/api/transparency/export" title="صفحة الشفافية" label="تصدير الصفحة" formats={["docx", "print", "text"]} />
          <a className="btn sm" href="/api/transparency/export?fmt=html" download>HTML لموقعكم</a>
        </div>
        <span className="mu">اكتب ما يعرفه قراؤكم عن طريقة عملكم. تُصدَّر الصفحة لتنشرها أنت على موقع الجهة؛ البرنامج لا ينشر شيئًا، ولا تقييمات للمواقع فيها.</span>
        {t.fields.map((f) => (
          <label key={f.key} className="fld">{f.label}
            <textarea className="inp" rows={f.key === "methodology" ? 4 : 2} dir="auto" style={{ height: "auto", padding: 10 }} disabled={!t.can_edit}
              value={vals[f.key] ?? ""} onChange={(e) => setVals({ ...vals, [f.key]: e.target.value })} />
          </label>
        ))}
        <details><summary className="mu">تعريف الأحكام (يُضاف تلقائيًا بعد «منهجية التحقق»)</summary>
          {t.glossary.map((g) => <div key={g.term} className="row"><span className="f"><b>{g.term}</b>{g.kind === "sub" ? " (وصف إضافي)" : ""}: {g.definition}<br /><span className="mu">مثال: {g.example}</span></span></div>)}
        </details>
        {t.can_edit && <button className="btn pri" style={{ alignSelf: "flex-start" }} disabled={busy} onClick={save}>احفظ الصفحة</button>}
      </section>
      <section className="card">
        <h2>اسم الجهة في ClaimReview</h2>
        <span className="mu">يظهر صاحبًا لكل تحقق تصدّرونه لمحركات البحث ومنصات التحقق. الرابط موقعكم العام (https).</span>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <input className="inp" style={{ flex: "1 1 200px" }} value={author.name} disabled={!t.can_edit} onChange={(e) => setAuthor({ ...author, name: e.target.value })} aria-label="اسم الجهة" placeholder="اسم الجهة" />
          <input className="inp" dir="ltr" style={{ flex: "1 1 220px" }} value={author.url} disabled={!t.can_edit} onChange={(e) => setAuthor({ ...author, url: e.target.value })} aria-label="رابط موقع الجهة" placeholder="https://" />
          {t.can_edit && <button className="btn sm" disabled={busy} onClick={saveAuthor}>احفظ</button>}
        </div>
      </section>
      {msg && <div className={`msg ${msg.k}`} role={msg.k === "err" ? "alert" : "status"}>{msg.t}</div>}
    </div>
  );
}
