// البيئة التجريبية: تمارين منفصلة عن العمل الحقيقي. الحالات المنسوخة من ادّعاءات معتمدة تصل مُجهّلة،
// ويراجعها المدرّس (يعدّل النص ويتأكد أن لا اسم فاته التجهيل) قبل أن ينشرها لطلابه.
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../../api";
import { LoadState, NotFound, useLoad, useSubmit } from "../../ui/LoadState";

type Row = { id: number; title: string; level: string; published: boolean; scope: "open" | "class"; from_case: boolean; reviewed: boolean;
  anonymized: string; created_at: string };
type Full = Row & { instructions: string; material: { text: string }; labels: string[]; grades: string[];
  answer: { label: string; grade: string; key_points: string[]; explanation: string } };

export const SCOPE_AR = { open: "في التمارين العامة", class: "للصفوف فقط (الواجبات والتحدي)" };

export function Sandbox() {
  const l = useLoad(() => api<Row[]>("/api/classroom/exercises"), []);
  const rows = l.data ?? [];
  const drafts = rows.filter((r) => r.from_case && !r.reviewed);
  const rest = rows.filter((r) => !(r.from_case && !r.reviewed));
  return (
    <div className="cols">
      <div className="grow" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <section className="card" aria-labelledby="dr-h">
          <h2 id="dr-h">حالات تنتظر مراجعتك ({drafts.length})</h2>
          <span className="mu" style={{ fontSize: 14 }}>نسخها محرّر من ادّعاءات معتمدة بزر «انسخ إلى التدريب». حُذفت منها الأسماء والهواتف والبريد والحسابات والروابط آليًا؛
            راجعها لأن القواعد قد يفوتها اسم، ثم انشرها.</span>
          <LoadState l={l} what="التمارين" />
          {l.data && !drafts.length && <span className="mu">لا شيء ينتظر.</span>}
          {drafts.map((r) => (
            <div key={r.id} className="row">
              <span className="f"><Link to={`/training/sandbox/${r.id}`}><b>{r.title}</b></Link><br /><span className="mu" style={{ fontSize: 14 }}>جُهّل: {r.anonymized}</span></span>
              <Link className="btn sm pri" to={`/training/sandbox/${r.id}`}>راجع</Link>
            </div>
          ))}
        </section>
        <section className="card" aria-labelledby="all-h">
          <h2 id="all-h">كل التمارين ({rest.length})</h2>
          {rest.map((r) => (
            <div key={r.id} className="row">
              <span className="f"><Link to={`/training/sandbox/${r.id}`}><b>{r.title}</b></Link><br />
                <span className="mu" style={{ fontSize: 14 }}>{r.level} · {SCOPE_AR[r.scope]}{r.from_case ? " · من حالة حقيقية" : ""}</span></span>
              <span className={`pill ${r.published ? "p-ok" : "p-n"}`}>{r.published ? "منشور" : "غير منشور"}</span>
            </div>
          ))}
        </section>
      </div>
      <aside className="card side" aria-labelledby="sb-h">
        <h2 id="sb-h">ما البيئة التجريبية؟</h2>
        <p>مساحة تدريب منفصلة: لا يظهر شيء منها في البحث ولا التقارير ولا الإحصاءات ولا تقييم المواقع، ولا تصل تنبيهاتها إلى الصحفيين.</p>
        <p>منها تُبنى الواجبات وتحدي الأسبوع.</p>
      </aside>
    </div>
  );
}

export function SandboxEdit() {
  const { id = "" } = useParams();
  const l = useLoad(() => api<Full>(`/api/classroom/exercises/${id}`), [id], { notFound: true });
  if (!/^\d+$/.test(id) || l.notFound) return <NotFound what="التمرين" back="/training/sandbox" backLabel="البيئة التجريبية" />;
  if (!l.data) return <LoadState l={l} what="التمرين" />;
  return <Editor key={l.data.id} e={l.data} />;
}

function Editor({ e }: { e: Full }) {
  const nav = useNavigate();
  const [f, setF] = useState({ title: e.title, level: e.level, instructions: e.instructions, text: e.material.text ?? "",
    label: e.answer.label, grade: e.answer.grade, key_points: (e.answer.key_points ?? []).join("\n"), explanation: e.answer.explanation, scope: e.scope });
  const [err, setErr] = useState("");
  const [busy, guard] = useSubmit();
  const leftover = /\d{9,}|@\w|https?:\/\//.test(f.text + f.explanation);
  const save = (published: boolean) => guard(async () => {
    setErr("");
    try {
      await api(`/api/classroom/exercises/${e.id}`, { method: "PUT", body: { title: f.title, level: f.level, instructions: f.instructions, text: f.text, scope: f.scope, published,
        answer: { label: f.label, grade: f.grade, key_points: f.key_points.split("\n"), explanation: f.explanation } } });
      nav("/training/sandbox");
    } catch (x) { setErr((x as Error).message); }
  });
  return (
    <form className="cols" onSubmit={(ev) => { ev.preventDefault(); save(true); }}>
      <section className="card grow" aria-labelledby="ed-h" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        <span className="mu"><Link to="/training/sandbox">البيئة التجريبية</Link> › {e.from_case ? "حالة منسوخة" : "تمرين"}</span>
        <h2 id="ed-h">{e.from_case && !e.reviewed ? "راجع الحالة قبل نشرها" : "تعديل التمرين"}</h2>
        {e.from_case && <div className="msg">جُهّل آليًا: {e.anonymized}. اقرأ النص كاملًا: إن بقي اسم شخص أو رقم أو حساب فاستبدله بـ «الشخص (د)» ونحوه.</div>}
        {leftover && <div className="msg err" role="alert">يبدو أن في النص رقمًا طويلًا أو حسابًا أو رابطًا. تأكد قبل النشر.</div>}
        <label className="fld">العنوان<input className="inp" value={f.title} maxLength={300} onChange={(x) => setF({ ...f, title: x.target.value })} /></label>
        <label className="fld">التعليمات<input className="inp" value={f.instructions} onChange={(x) => setF({ ...f, instructions: x.target.value })} /></label>
        <label className="fld">المادة كما يراها الطالب<textarea className="inp" rows={10} value={f.text} onChange={(x) => setF({ ...f, text: x.target.value })} /></label>
      </section>
      <section className="card side wide-side" aria-labelledby="an-h" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        <h2 id="an-h">الحل النموذجي</h2>
        {e.from_case && <span className="mu" style={{ fontSize: 14 }}>من الحكم المعتمد وأدلته.</span>}
        <label className="fld">الحكم<select className="inp" value={f.label} onChange={(x) => setF({ ...f, label: x.target.value })}>{e.labels.map((x) => <option key={x}>{x}</option>)}</select></label>
        <label className="fld">درجة الدليل<select className="inp" value={f.grade} onChange={(x) => setF({ ...f, grade: x.target.value })}>{e.grades.map((x) => <option key={x}>{x}</option>)}</select></label>
        <label className="fld">النقاط الأساسية في التعليل (سطر لكل نقطة، والبدائل بـ |)<textarea className="inp" rows={3} value={f.key_points} onChange={(x) => setF({ ...f, key_points: x.target.value })} /></label>
        <label className="fld">الشرح<textarea className="inp" rows={5} value={f.explanation} onChange={(x) => setF({ ...f, explanation: x.target.value })} /></label>
        <label className="fld">المستوى<select className="inp" value={f.level} onChange={(x) => setF({ ...f, level: x.target.value })}><option>مبتدئ</option><option>متوسط</option><option>متقدم</option></select></label>
        <fieldset className="pick"><legend><b>أين يظهر؟</b></legend>
          {(["class", "open"] as const).map((s) => <label key={s} className="chk"><input type="radio" name="scope" checked={f.scope === s} onChange={() => setF({ ...f, scope: s })} /><span>{SCOPE_AR[s]}</span></label>)}
        </fieldset>
        {err && <div className="msg err" role="alert">{err}</div>}
        <button className="btn pri" disabled={busy || !f.title.trim() || !f.text.trim()}>{busy ? "يُحفظ…" : e.published ? "احفظ" : "انشر"}</button>
        <button type="button" className="btn" disabled={busy} onClick={() => save(false)}>{e.published ? "أوقف النشر" : "احفظ دون نشر"}</button>
      </section>
    </form>
  );
}

/** زر في بطاقة الادّعاء المعتمد: نسخة مُجهّلة إلى التدريب تنتظر مراجعة المدرّس. */
export function CopyToTraining({ cid }: { cid: number }) {
  const nav = useNavigate();
  const [m, setM] = useState<{ k: string; t: string } | null>(null);
  const [busy, guard] = useSubmit();
  const go = () => guard(async () => {
    setM(null);
    try {
      const r = await api<{ id: number; anonymized: string; can_review: boolean }>(`/api/claims/${cid}/to-training`, { method: "POST" });
      if (r.can_review) nav(`/training/sandbox/${r.id}`);
      else setM({ k: "ok", t: `نُسخت الحالة إلى التدريب مُجهّلة (${r.anonymized}). تنتظر مراجعة المدرّس قبل أن يراها الطلاب.` });
    } catch (x) { setM({ k: "err", t: (x as Error).message }); }
  });
  return (
    <section className="card" aria-labelledby="ctt-h">
      <h2 id="ctt-h">للتدريب</h2>
      <span className="mu" style={{ fontSize: 14 }}>حوّل هذه الحالة إلى تمرين: تُحذف الأسماء والهواتف والبريد والحسابات، ويصير الحكم المعتمد حلًّا نموذجيًا. لا تتغيّر الحالة الأصلية.</span>
      <button type="button" className="btn" style={{ alignSelf: "flex-start" }} disabled={busy} onClick={go}>{busy ? "يُنسخ…" : "انسخ إلى التدريب"}</button>
      {m && <div className={`msg ${m.k}`} role="status">{m.t}</div>}
    </section>
  );
}
