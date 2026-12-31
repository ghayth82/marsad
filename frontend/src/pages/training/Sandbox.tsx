// البيئة التجريبية: تمارين منفصلة عن العمل الحقيقي. الحالات المنسوخة من ادّعاءات معتمدة تصل مُجهّلة،
// ويراجعها المدرّس (يعدّل النص ويتأكد أن لا اسم فاته التجهيل) قبل أن ينشرها لطلابه.
import { Fragment, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../../api";
import { askConfirm } from "../../ui/confirm";
import { countAr } from "../../lib/i18n";
import { LoadState, NotFound, useLoad, useSubmit } from "../../ui/LoadState";
import { KeyPointsEditor } from "./parts";

type Row = { id: number; title: string; level: string; published: boolean; scope: "open" | "class"; from_case: boolean; reviewed: boolean;
  anonymized: string; created_at: string };
type Full = Row & { instructions: string; material: { text: string; evidence?: string[] }; labels: string[]; grades: string[];
  investigate?: string[]; lab?: { image_url?: string; exif?: string; lat?: number; lon?: number; when?: string };
  steps_all?: Record<string, { title: string; how: string }>;
  answer: { label: string; grade: string; key_points: string[]; explanation: string } };

const SUSPECTS = { one: "كلمة", two: "كلمتان", few: "كلمات", many: "كلمة", zero: "", fem: true };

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
          <span className="mu" style={{ fontSize: 14 }}>نسخها محرّر من شائعات معتمدة بزر «انسخ إلى التدريب». حُذفت منها الأسماء والهواتف والبريد والحسابات والروابط آليًا؛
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
        <h2 id="sb-h">ما «حالات للتدريب»؟</h2>
        <p>مساحة تدريب منفصلة: لا يظهر شيء منها في البحث ولا التقارير ولا الإحصاءات ولا تقييم المواقع، ولا تصل تنبيهاتها إلى الصحفيين.</p>
        <p>منها تُبنى الواجبات وتحدي الأسبوع.</p>
      </aside>
    </div>
  );
}

export function SandboxEdit() {
  const { id = "" } = useParams();
  const l = useLoad(() => api<Full>(`/api/classroom/exercises/${id}`), [id], { notFound: true });
  if (!/^\d+$/.test(id) || l.notFound) return <NotFound what="التمرين" back="/training/sandbox" backLabel="حالات للتدريب" />;
  if (!l.data) return <LoadState l={l} what="التمرين" />;
  return <Editor key={l.data.id} e={l.data} />;
}

type Suspect = { start: number; end: number; text: string; why: string };

/** النص مع إبراز ما يُشتبه أنه بقي من أسماء وأرقام (المواضع من الخادم على النص نفسه). */
export function Highlighted({ text, marks }: { text: string; marks: Suspect[] }) {
  const parts: React.ReactNode[] = [];
  let pos = 0;
  // مواضع قديمة لا تطابق النص بعد تعديله تُترك حتى يصل الفحص الجديد
  marks.filter((m) => m.start >= 0 && m.end <= text.length && text.slice(m.start, m.end) === m.text).forEach((m, i) => {
    if (m.start < pos) return;
    parts.push(<Fragment key={`t${i}`}>{text.slice(pos, m.start)}</Fragment>);
    parts.push(<mark key={`m${i}`} className="suspect" title={m.why}>{text.slice(m.start, m.end)}</mark>);
    pos = m.end;
  });
  parts.push(<Fragment key="end">{text.slice(pos)}</Fragment>);
  return <span className="hl-text">{parts}</span>;
}

function useSuspects(texts: string[]) {
  const [res, setRes] = useState<Suspect[][]>([]);
  const key = JSON.stringify(texts);
  useEffect(() => {
    const t = window.setTimeout(() => {
      api<{ suspects: Suspect[][] }>("/api/classroom/anonymize/check", { method: "POST", body: { texts } }).then((r) => setRes(r.suspects), () => setRes([]));
    }, 400);
    return () => window.clearTimeout(t);
  }, [key]);
  return res;
}

function Editor({ e }: { e: Full }) {
  const nav = useNavigate();
  const draft = e.from_case && !e.reviewed;
  const orig = useLoad(() => (draft ? api<{ text: string; explanation: string }>(`/api/classroom/exercises/${e.id}/original`) : Promise.resolve(null)), [e.id, draft]);
  const [checked, setChecked] = useState(false);
  const [f, setF] = useState({ title: e.title, level: e.level, instructions: e.instructions, text: e.material.text ?? "",
    label: e.answer.label, grade: e.answer.grade, explanation: e.answer.explanation, scope: e.scope,
    evidence: (e.material.evidence ?? []).join("\n") });
  const [kp, setKp] = useState<string[]>(e.answer.key_points ?? []);
  const [inv, setInv] = useState<string[]>(e.investigate ?? []);
  const [lab, setLab] = useState({ image_url: e.lab?.image_url ?? "", exif: e.lab?.exif ?? "", lat: e.lab?.lat?.toString() ?? "", lon: e.lab?.lon?.toString() ?? "", when: e.lab?.when ?? "" });
  const [err, setErr] = useState("");
  const [busy, guard] = useSubmit();
  const sus = useSuspects([f.text, f.explanation, f.title, kp.join("\n"), f.evidence]);
  const nSus = sus.reduce((n, x) => n + x.length, 0);
  const save = (published: boolean) => guard(async () => {
    setErr("");
    try {
      await api(`/api/classroom/exercises/${e.id}`, { method: "PUT", body: { title: f.title, level: f.level, instructions: f.instructions, text: f.text, scope: f.scope, published,
        anonymization_checked: checked, evidence: f.evidence.split("\n").map((x) => x.trim()).filter(Boolean), investigate: inv,
        lab: { ...lab, lat: lab.lat || null, lon: lab.lon || null },
        answer: { label: f.label, grade: f.grade, key_points: kp.filter((x) => x.trim()), explanation: f.explanation } } });
      nav("/training/sandbox");
    } catch (x) { setErr((x as Error).message); }
  });
  return (
    <form className="cols" onSubmit={(ev) => { ev.preventDefault(); save(true); }}>
      <section className="card grow" aria-labelledby="ed-h" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        <span className="mu"><Link to="/training/sandbox">حالات للتدريب</Link> › {e.from_case ? "حالة منسوخة" : "تمرين"}</span>
        <h2 id="ed-h">{e.from_case && !e.reviewed ? "راجع الحالة قبل نشرها" : "تعديل التمرين"}</h2>
        {e.from_case && <div className="msg">جُهّل آليًا: {e.anonymized}. اقرأ النص كاملًا وقارنه بالأصل: إن بقي اسم شخص أو جهة أو رقم أو حساب فاستبدله بـ «الشخص (د)» ونحوه.</div>}
        {nSus > 0 && <div className="msg err" role="alert">{countAr(nSus, SUSPECTS)} قد تكون اسمًا أو رقمًا بقي دون تجهيل، وهي مُبرزة بالأصفر أدناه. راجعها قبل النشر.</div>}
        <label className="fld">العنوان<input className="inp" value={f.title} maxLength={300} onChange={(x) => setF({ ...f, title: x.target.value })} /></label>
        {!!sus[2]?.length && <div className="hl-preview" aria-label="العنوان مع الإبراز"><Highlighted text={f.title} marks={sus[2]} /></div>}
        <label className="fld">التعليمات<input className="inp" value={f.instructions} onChange={(x) => setF({ ...f, instructions: x.target.value })} /></label>
        <div className={draft ? "compare" : ""}>
          {draft && (
            <div className="compare-col">
              <b>الأصل قبل التجهيل (لا يراه الطلاب، ويختفي بعد النشر)</b>
              <LoadState l={orig} what="الأصل" />
              {orig.data && <div className="card material orig" aria-label="النص الأصلي قبل التجهيل">{orig.data.text}</div>}
            </div>
          )}
          <div className="compare-col">
            <label className="fld">المادة كما يراها الطالب<textarea className="inp" rows={10} value={f.text} onChange={(x) => setF({ ...f, text: x.target.value })} /></label>
            <b className="mu" style={{ fontSize: 14 }}>معاينة مع إبراز ما يُشتبه فيه</b>
            <div className="card material hl-preview" aria-label="المادة مع إبراز ما يُشتبه أنه بقي"><Highlighted text={f.text} marks={sus[0] ?? []} /></div>
          </div>
        </div>
        {!!sus[0]?.length && <ul className="suspects" aria-label="ما يُشتبه فيه">{sus[0].map((x, i) => <li key={i}><mark className="suspect">{x.text}</mark> — {x.why}</li>)}</ul>}
        <label className="fld">ما وجده الفريق: الأدلة (سطر لكل دليل). لا يراها الطالب في المادة؛ تكشفها له خطوة بعد خطوة من الواجب، أو يكشفها هو بنقاط.
          <textarea className="inp" rows={5} value={f.evidence} onChange={(x) => setF({ ...f, evidence: x.target.value })} /></label>
        {!!sus[4]?.length && <div className="card material hl-preview" aria-label="الأدلة مع الإبراز"><Highlighted text={f.evidence} marks={sus[4]} /></div>}
        {e.steps_all && (
          <fieldset className="pick"><legend><b>«حقق بنفسك»: خطوات يقوم بها الطالب بالأدوات</b></legend>
            {Object.entries(e.steps_all).map(([k, v]) => (
              <label key={k} className="chk"><input type="checkbox" checked={inv.includes(k)}
                onChange={(x) => setInv(x.target.checked ? [...inv, k] : inv.filter((y) => y !== k))} /><span>{v.title}</span></label>
            ))}
            {inv.length > 0 && <>
              <label className="fld">رابط الصورة (للبحث العكسي)<input className="inp" dir="ltr" value={lab.image_url} onChange={(x) => setLab({ ...lab, image_url: x.target.value })} /></label>
              <label className="fld">بيانات الصورة (EXIF) كما تظهر للطالب<textarea className="inp" rows={2} value={lab.exif} onChange={(x) => setLab({ ...lab, exif: x.target.value })} /></label>
              <div className="row" style={{ gap: 6 }}>
                <label className="fld">خط العرض<input className="inp" dir="ltr" value={lab.lat} onChange={(x) => setLab({ ...lab, lat: x.target.value })} /></label>
                <label className="fld">خط الطول<input className="inp" dir="ltr" value={lab.lon} onChange={(x) => setLab({ ...lab, lon: x.target.value })} /></label>
                <label className="fld">الوقت المدّعى<input className="inp" dir="ltr" placeholder="2026-12-24 12:00" value={lab.when} onChange={(x) => setLab({ ...lab, when: x.target.value })} /></label>
              </div>
              <span className="mu" style={{ fontSize: 14 }}>لتصحيح الخطوات آليًا أضف إلى معايير الواجب معيارًا من نوع «خطوات التحقق».</span>
            </>}
          </fieldset>
        )}
      </section>
      <section className="card side wide-side" aria-labelledby="an-h" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        <h2 id="an-h">الحل النموذجي</h2>
        {e.from_case && <span className="mu" style={{ fontSize: 14 }}>من الحكم المعتمد وأدلته.</span>}
        <label className="fld">الحكم<select className="inp" value={f.label} onChange={(x) => setF({ ...f, label: x.target.value })}>{e.labels.map((x) => <option key={x}>{x}</option>)}</select></label>
        <label className="fld">درجة الدليل<select className="inp" value={f.grade} onChange={(x) => setF({ ...f, grade: x.target.value })}>{e.grades.map((x) => <option key={x}>{x}</option>)}</select></label>
        <KeyPointsEditor value={kp} onChange={setKp} />
        <label className="fld">الشرح<textarea className="inp" rows={5} value={f.explanation} onChange={(x) => setF({ ...f, explanation: x.target.value })} /></label>
        {!!sus[1]?.length && <div className="card material hl-preview" aria-label="الشرح مع الإبراز"><Highlighted text={f.explanation} marks={sus[1]} /></div>}
        {draft && orig.data?.explanation && <details><summary>الشرح الأصلي قبل التجهيل</summary><p className="orig">{orig.data.explanation}</p></details>}
        <label className="fld">المستوى<select className="inp" value={f.level} onChange={(x) => setF({ ...f, level: x.target.value })}><option>مبتدئ</option><option>متوسط</option><option>متقدم</option></select></label>
        <fieldset className="pick"><legend><b>أين يظهر؟</b></legend>
          {(["class", "open"] as const).map((s) => <label key={s} className="chk"><input type="radio" name="scope" checked={f.scope === s} onChange={() => setF({ ...f, scope: s })} /><span>{SCOPE_AR[s]}</span></label>)}
        </fieldset>
        {draft && (
          <label className="chk review-check">
            <input type="checkbox" checked={checked} onChange={(x) => setChecked(x.target.checked)} />
            <span><b>راجعتُ التجهيل</b>: قرأت المادة والشرح والعنوان كاملة وقارنتها بالأصل، ولم يبقَ اسم أو رقم خاص.</span>
          </label>
        )}
        {err && <div className="msg err" role="alert">{err}</div>}
        <button className="btn pri" disabled={busy || !f.title.trim() || !f.text.trim() || (draft && !checked)}
          title={draft && !checked ? "ضع علامة «راجعتُ التجهيل» أولًا" : undefined}>{busy ? "يُحفظ…" : e.published ? "احفظ" : "انشر"}</button>
        <button type="button" className="btn" disabled={busy} onClick={() => save(false)}>{e.published ? "أوقف النشر" : "احفظ دون نشر"}</button>
        <button type="button" className="btn danger" disabled={busy} onClick={() => guard(async () => {
          if (!(await askConfirm({ title: "حذف التمرين", danger: true, ok: "احذف التمرين",
            message: "يختفي التمرين من القوائم. يبقى 30 يومًا في «المحذوفات» وتستطيع استرجاعه، ثم يُحذف نهائيًا. التمرين المستعمل في واجب لا يُحذف قبل إزالته من الواجب." }))) return;
          try { await api(`/api/classroom/exercises/${e.id}`, { method: "DELETE" }); nav("/training/sandbox"); }
          catch (x) { setErr((x as Error).message); }
        })}>احذف التمرين</button>
      </section>
    </form>
  );
}

/** زر في بطاقة الادّعاء المعتمد: نسخة مُجهّلة إلى التدريب تنتظر مراجعة المدرّس. */
export function CopyToTraining({ cid }: { cid: number }) {
  const nav = useNavigate();
  const st = useLoad(() => api<{ copied: boolean; id?: number; published?: boolean; can_review?: boolean }>(`/api/claims/${cid}/to-training`), [cid]);
  const [m, setM] = useState<{ k: string; t: string } | null>(null);
  const [busy, guard] = useSubmit();
  const go = () => guard(async () => {
    setM(null);
    try {
      const r = await api<{ id: number; anonymized: string; can_review: boolean }>(`/api/claims/${cid}/to-training`, { method: "POST" });
      if (r.can_review) nav(`/training/sandbox/${r.id}`);
      else { setM({ k: "ok", t: `نُسخت الحالة إلى التدريب مُجهّلة (${r.anonymized}). تنتظر مراجعة المدرّس قبل أن يراها الطلاب.` }); await st.reload(); }
    } catch (x) { setM({ k: "err", t: (x as Error).message }); }
  });
  const s = st.data;
  return (
    <section className="card" aria-labelledby="ctt-h">
      <h2 id="ctt-h">للتدريب</h2>
      <span className="mu" style={{ fontSize: 14 }}>حوّل هذه الحالة إلى تمرين: تُحذف الأسماء والهواتف والبريد والحسابات، ويصير الحكم المعتمد حلًّا نموذجيًا. لا تتغيّر الحالة الأصلية.</span>
      {s?.copied ? (
        <>
          <button type="button" className="btn" style={{ alignSelf: "flex-start" }} disabled>نُسخ إلى التدريب</button>
          <span className="mu" style={{ fontSize: 14 }}>{s.published ? "راجعه مدرّس ونشره للتدريب." : "ينتظر مراجعة المدرّس قبل أن يراه الطلاب."}
            {s.can_review && s.id ? <> <Link to={`/training/sandbox/${s.id}`}>افتح التمرين</Link></> : null}</span>
        </>
      ) : (
        <button type="button" className="btn" style={{ alignSelf: "flex-start" }} disabled={busy || !s} onClick={go}>{busy ? "يُنسخ…" : "انسخ إلى التدريب"}</button>
      )}
      {m && <div className={`msg ${m.k}`} role="status">{m.t}</div>}
    </section>
  );
}
