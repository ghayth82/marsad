// «صفحة الشفافية»: منهجية الجهة وتعريف الأحكام وسياسة التصحيح والشكاوى وعدم الانحياز والتمويل والملكية والتواصل،
// تُكتب هنا وتُصدَّر Word أو HTML لموقع الجهة نفسه. لا تقييمات ولا أسماء مواقع إخبارية فيها. ومعها اسم الجهة ورابطها في ClaimReview.
import { useEffect, useState } from "react";
import { api } from "../../api";
import { ExportMenu } from "../../components/ExportMenu";
import { LoadState, useLoad, useSubmit } from "../../ui/LoadState";

type Field = { key: string; label: string; value: string };
type Funder = { name: string; year: string; pct: number | null; kind: string };
type Bio = { name: string; role: string; bio: string };
type Structured = { funders: Funder[]; bios: Bio[]; legal_form: string; editorial_control: string; staff_policy: string; sponsored: string;
  signatory: { ifcn: boolean; efcsn: boolean }; complaint_link: string };
type T = { fields: Field[]; org: string; glossary: { term: string; kind: string; definition: string; example: string }[]; can_edit: boolean;
  generated?: { methodology: string; corrections: string }; warnings?: string[]; structured?: Structured;
  completeness?: { key: string; title: string; ok: boolean; criterion: string }[]; legal_forms?: Record<string, string>; funder_kinds?: Record<string, string>; ifcn_complaint?: string };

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
        {t.warnings?.map((w, i) => <div key={i} className="msg warn" role="note" data-transparency-drift>{w}</div>)}
        {t.fields.map((f) => (
          <label key={f.key} className="fld">{f.label}
            <textarea className="inp" rows={f.key === "methodology" ? 4 : 2} dir="auto" style={{ height: "auto", padding: 10 }} disabled={!t.can_edit}
              value={vals[f.key] ?? ""} onChange={(e) => setVals({ ...vals, [f.key]: e.target.value })} />
            {t.can_edit && t.generated && (f.key === "methodology" || f.key === "corrections") && (vals[f.key] ?? "") !== t.generated[f.key] &&
              <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} onClick={() => setVals({ ...vals, [f.key]: t.generated![f.key as "methodology" | "corrections"] })}>اكتبها من إعداداتنا</button>}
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
      {t.structured && <StructuredFields t={t} onSaved={l.reload} />}
      {msg && <div className={`msg ${msg.k}`} role={msg.k === "err" ? "alert" : "status"}>{msg.t}</div>}
    </div>
  );
}

/** ما تفحصه IFCN وEFCSN فعلًا، حقولًا منظمة (K5 N2). اسم الممول لا يخرج إلا إن كُتب هنا. */
function StructuredFields({ t, onSaved }: { t: T; onSaved: () => unknown }) {
  const [s, setS] = useState<Structured>(t.structured!);
  const [msg, setMsg] = useState<{ k: string; t: string } | null>(null);
  const set = <K extends keyof Structured>(k: K, v: Structured[K]) => setS({ ...s, [k]: v });
  const save = async () => {
    setMsg(null);
    try { await api("/api/newsroom/transparency", { method: "PUT", body: s }); setMsg({ k: "ok", t: "حُفظت الحقول المنظمة." }); await onSaved(); }
    catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  };
  const dis = !t.can_edit;
  return (
    <section className="card" data-transparency-structured>
      <h2>ما يفحصه المقيّمون (IFCN وEFCSN)</h2>
      {t.completeness && <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>{t.completeness.map((c) => <span key={c.key} className={`pill ${c.ok ? "p-ok" : "p-warn"}`} title={c.criterion}>{c.ok ? "✓" : "ناقص"} {c.title}</span>)}</div>}
      <label className="fld" style={{ maxWidth: 320 }}>الشكل القانوني<select className="inp" disabled={dis} value={s.legal_form} onChange={(e) => set("legal_form", e.target.value)}>
        {Object.entries(t.legal_forms ?? {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
      <label className="fld">من يتحكم بالقرار التحريري<textarea className="inp" rows={2} style={{ height: "auto" }} disabled={dis} value={s.editorial_control} onChange={(e) => set("editorial_control", e.target.value)} placeholder="مثلًا: رئيس التحرير وحده، ولا يتدخل الممولون في اختيار الشائعات أو أحكامها." /></label>
      <fieldset><legend>الممولون</legend>
        <span className="mu">كل جهة بنسبتها من التمويل السنوي (تُذكر كل جهة بـ5٪ فأكثر)، ونوعها: مؤسسة مانحة، جهة حكومية، منصة رقمية...</span>
        {s.funders.map((f, i) => <div key={i} className="row" style={{ gap: 6, flexWrap: "wrap" }}>
          <input className="inp" style={{ flex: "1 1 180px" }} aria-label="اسم الجهة" disabled={dis} value={f.name} onChange={(e) => set("funders", s.funders.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))} />
          <select className="inp" style={{ width: 150 }} aria-label="النوع" disabled={dis} value={f.kind} onChange={(e) => set("funders", s.funders.map((x, j) => (j === i ? { ...x, kind: e.target.value } : x)))}>
            {Object.entries(t.funder_kinds ?? {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
          <input className="inp" style={{ width: 90 }} aria-label="السنة" disabled={dis} value={f.year} onChange={(e) => set("funders", s.funders.map((x, j) => (j === i ? { ...x, year: e.target.value } : x)))} />
          <input className="inp" style={{ width: 90 }} type="number" min={0} max={100} aria-label="النسبة ٪" disabled={dis} value={f.pct ?? ""} onChange={(e) => set("funders", s.funders.map((x, j) => (j === i ? { ...x, pct: e.target.value === "" ? null : Number(e.target.value) } : x)))} />
          {!dis && <button type="button" className="btn sm" onClick={() => set("funders", s.funders.filter((_, j) => j !== i))}>احذف</button>}
        </div>)}
        {!dis && <button type="button" className="btn sm" onClick={() => set("funders", [...s.funders, { name: "", year: String(new Date().getFullYear()), pct: null, kind: "foundation" }])}>أضف ممولًا</button>}
      </fieldset>
      <fieldset><legend>فريق التحرير</legend>
        {s.bios.map((b, i) => <div key={i} className="row" style={{ gap: 6, flexWrap: "wrap" }}>
          <input className="inp" style={{ width: 180 }} aria-label="الاسم" disabled={dis} value={b.name} onChange={(e) => set("bios", s.bios.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))} />
          <input className="inp" style={{ width: 160 }} aria-label="الصفة" disabled={dis} value={b.role} onChange={(e) => set("bios", s.bios.map((x, j) => (j === i ? { ...x, role: e.target.value } : x)))} />
          <input className="inp" style={{ flex: "1 1 220px" }} aria-label="نبذة" disabled={dis} value={b.bio} onChange={(e) => set("bios", s.bios.map((x, j) => (j === i ? { ...x, bio: e.target.value } : x)))} />
          {!dis && <button type="button" className="btn sm" onClick={() => set("bios", s.bios.filter((_, j) => j !== i))}>احذف</button>}
        </div>)}
        {!dis && <button type="button" className="btn sm" onClick={() => set("bios", [...s.bios, { name: "", role: "", bio: "" }])}>أضف شخصًا</button>}
      </fieldset>
      <label className="fld">عدم انحياز الموظفين<textarea className="inp" rows={2} style={{ height: "auto" }} disabled={dis} value={s.staff_policy} onChange={(e) => set("staff_policy", e.target.value)} placeholder="مثلًا: لا يعمل في الفريق عضو حزب، ولا يعلن موظفونا مواقف حزبية." /></label>
      <label className="fld">المحتوى الممول والإعلانات<textarea className="inp" rows={2} style={{ height: "auto" }} disabled={dis} value={s.sponsored} onChange={(e) => set("sponsored", e.target.value)} placeholder="مثلًا: لا ننشر محتوى ممولًا، ولا يؤثر أي إعلان في اختيار الشائعات." /></label>
      <fieldset><legend>شبكات التحقق الموقّعة (اختياري)</legend>
        <label className="chk"><input type="checkbox" disabled={dis} checked={s.signatory.ifcn} onChange={(e) => set("signatory", { ...s.signatory, ifcn: e.target.checked })} />وقّعنا مدوّنة IFCN</label>
        <label className="chk"><input type="checkbox" disabled={dis} checked={s.signatory.efcsn} onChange={(e) => set("signatory", { ...s.signatory, efcsn: e.target.checked })} />أعضاء في EFCSN</label>
        {(s.signatory.ifcn || s.signatory.efcsn) && <label className="fld">رابط الشكوى إلى الشبكة<input className="inp" dir="ltr" disabled={dis} value={s.complaint_link} placeholder={t.ifcn_complaint} onChange={(e) => set("complaint_link", e.target.value)} /></label>}
      </fieldset>
      {t.can_edit && <button className="btn pri" style={{ alignSelf: "flex-start" }} onClick={save}>احفظ الحقول المنظمة</button>}
      {msg && <div className={`msg ${msg.k}`} role={msg.k === "err" ? "alert" : "status"}>{msg.t}</div>}
    </section>
  );
}
