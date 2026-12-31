// الشاشة 14 (جزء): الوضع التدريبي — التمارين، والدروس التفاعلية، والصفوف الدراسية، والبيئة التجريبية.
import { useEffect, useState } from "react";
import { Link, NavLink, Route, Routes, useNavigate, useParams } from "react-router-dom";
import { api } from "../../api";
import { countAr, fmtDateTimeAr } from "../../lib/i18n";
import { useCan } from "../../session";
import { LoadState, NotFound, PageNotFound, useLoad, useSubmit } from "../../ui/LoadState";
import { AssignmentPage, ClassPage, Classes, MyGrades } from "./Classes";
import { LessonPage, Lessons } from "./Lessons";
import { LessonEditorForm, LessonEditorList, Trash } from "./LessonEditor";
import { Sandbox, SandboxEdit } from "./Sandbox";
import { KeyPointsEditor, MaterialPanel, type ExerciseView } from "./parts";
import "../../styles/training.css";
import { VERDICT_LABELS } from "../../lib/verdicts";

type Ex = ExerciseView & { id: number; title: string; level: string; instructions: string; labels: string[]; grades: string[];
  answer?: { label: string; grade: string; key_points: string[]; explanation: string }; submissions: Sub[] };
type Sub = { id: number; attempt: number; response: { label: string; grade: string; reasoning: string }; score: number; final_score: number;
  feedback: { label: string; grade: string; reasoning: string; missed: string[]; hints?: string }; trainer_score: number | null; trainer_note: string; user?: string };

export function Training() {
  const can = useCan();
  const tabs = [
    { to: "/training", ar: "التمارين", end: true, ok: true },
    { to: "/training/lessons", ar: "الدروس", ok: true },
    { to: "/training/classes", ar: "الصفوف", ok: true },
    { to: "/training/grades", ar: "درجاتي", ok: !can("classes.teach") },
    { to: "/training/sandbox", ar: "حالات للتدريب", ok: can("training.manage") },
    { to: "/training/trash", ar: "المحذوفات", ok: can("classes.teach") || can("training.manage") || can("users.manage") },
  ].filter((t) => t.ok);
  const editor = can("classes.teach") || can("users.manage");
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <nav className="tabs" aria-label="أقسام التدريب">
        {tabs.map((t) => <NavLink key={t.to} to={t.to} end={t.end} className={({ isActive }) => (isActive ? "on" : "")}>{t.ar}</NavLink>)}
      </nav>
      <Routes>
        <Route index element={<List />} />
        <Route path="lessons" element={<Lessons />} />
        <Route path="lessons/manage" element={editor ? <LessonEditorList /> : <PageNotFound />} />
        <Route path="lessons/manage/:key" element={editor ? <LessonEditorForm /> : <PageNotFound />} />
        <Route path="lessons/:key" element={<LessonPage />} />
        <Route path="trash" element={editor || can("training.manage") ? <Trash /> : <PageNotFound />} />
        <Route path="classes" element={<Classes />} />
        <Route path="classes/:id" element={<ClassPage />} />
        <Route path="assignments/:id" element={<AssignmentPage />} />
        <Route path="grades" element={<MyGrades />} />
        <Route path="sandbox" element={can("training.manage") ? <Sandbox /> : <PageNotFound />} />
        <Route path="sandbox/:id" element={can("training.manage") ? <SandboxEdit /> : <PageNotFound />} />
        <Route path=":id" element={<ExerciseRoute />} />
        <Route path="*" element={<PageNotFound />} />
      </Routes>
    </div>
  );
}

function ExerciseRoute() {
  const { id = "" } = useParams();
  if (!/^\d+$/.test(id)) return <NotFound what="التمرين" back="/training" backLabel="كل التمارين" />;
  return <Exercise id={Number(id)} />;
}

type OverviewData = { lessons_done: number; lessons_total: number; open_assignments: { id: number; title: string; class_name: string; due_at: string | null }[];
  drafts: number; can_teach: boolean };

function Overview() {
  const l = useLoad(() => api<OverviewData>("/api/classroom/overview"), []);
  const d = l.data;
  if (!d) return null;
  return (
    <section className="card side" aria-labelledby="ov-h">
      <h2 id="ov-h">ما ينتظرك</h2>
      {d.drafts > 0 && <div className="row"><span className="f">{countAr(d.drafts, { one: "حالة منسوخة تنتظر", two: "حالتان منسوختان تنتظران", few: "حالات منسوخة تنتظر", many: "حالة منسوخة تنتظر", zero: "" })} مراجعتك</span><Link className="btn sm" to="/training/sandbox">راجع</Link></div>}
      {d.open_assignments.map((a) => (
        <div key={a.id} className="row"><span className="f"><Link to={`/training/assignments/${a.id}`}><b>{a.title}</b></Link><br />
          <span className="mu" style={{ fontSize: 14 }}>{a.class_name}{a.due_at ? ` · التسليم ${fmtDateTimeAr(a.due_at)}` : ""}</span></span></div>
      ))}
      <div className="row"><span className="f">الدروس: أتممت {d.lessons_done} من {d.lessons_total}</span><Link className="btn sm" to="/training/lessons">الدروس</Link></div>
      {!d.open_assignments.length && !d.can_teach && <span className="mu" style={{ fontSize: 14 }}>لا واجبات مفتوحة. <Link to="/training/classes">انضم إلى صف</Link> برمز من مدرّسك.</span>}
    </section>
  );
}

function List() {
  const can = useCan();
  const nav = useNavigate();
  const l = useLoad(() => api<{ id: number; title: string; level: string; published: boolean; scope?: string; my_score: number | null }[]>("/api/training"), []);
  const rows = l.data ?? [];
  return (
    <div className="cols">
      <section className="card grow">
        <h2>تمارين التحقق</h2>
        <span className="mu" style={{ fontSize: 13 }}>اقرأ المادة، احكم عليها، واختر درجة الدليل، واكتب تعليلك. يُصحَّح التمرين فورًا ويظهر الحل النموذجي بعد إجابتك.</span>
        <LoadState l={l} what="التمارين" />
        {l.data && !rows.length && <span className="mu">لا تمارين بعد.{can("training.manage") ? " أنشئ أول تمرين من «تمرين جديد»." : " يضيفها المدرّب."}</span>}
        {rows.map((e) => (
          <div key={e.id} className="row">
            <span className="f"><Link to={`/training/${e.id}`}><b>{e.title}</b></Link><br /><span className="mu" style={{ fontSize: 12 }}>{e.level}{!e.published ? " · غير منشور" : ""}{e.scope === "class" ? " · للصفوف فقط" : ""}</span></span>
            {e.my_score != null ? <span className={`pill ${e.my_score >= 75 ? "p-ok" : e.my_score >= 50 ? "p-warn" : "p-bad"}`}>{Math.round(e.my_score)} / 100</span> : <span className="pill p-n">لم يُحل</span>}
          </div>
        ))}
      </section>
      <div className="side" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <Overview />
        {can("training.manage") && <NewExercise onDone={(id) => nav(`/training/${id}`)} />}
      </div>
    </div>
  );
}

function Exercise({ id }: { id: number }) {
  const can = useCan();
  const l = useLoad(() => api<Ex>(`/api/training/${id}`), [id], { notFound: true });
  const e = l.data;
  const [f, setF] = useState({ label: "", grade: "", reasoning: "" });
  const [busy, guard] = useSubmit();
  const [err, setErr] = useState("");
  const res = e ? e.submissions[e.submissions.length - 1] ?? null : null;
  if (l.notFound) return <NotFound what="التمرين" back="/training" backLabel="كل التمارين" />;
  if (!e) return <LoadState l={l} what="التمرين" />;
  const submit = (ev: React.FormEvent) => {
    ev.preventDefault();
    return guard(async () => {
      setErr("");
      try { await api(`/api/training/${id}/submit`, { method: "POST", body: f }); await l.reload(); } catch (x) { setErr((x as Error).message); }
    });
  };
  return (
    <div className="cols">
      <div className="grow">
        <section className="card">
          <span className="mu"><Link to="/training">التمارين</Link> › {e.level}</span>
          <h2>{e.title}</h2>
          <p>{e.instructions}</p>
          <MaterialPanel e={e} hintUrl={`/api/training/${id}/hint`} onHint={() => l.reload()} done={!!res} />
        </section>
        <form className="card" onSubmit={submit} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <h2>{res ? `محاولة جديدة (${res.attempt + 1})` : "إجابتك"}</h2>
          <label className="fld">الحكم<select className="inp" value={f.label} onChange={(x) => setF({ ...f, label: x.target.value })}><option value="">اختر…</option>{e.labels.map((l) => <option key={l}>{l}</option>)}</select></label>
          <label className="fld">درجة الدليل<select className="inp" value={f.grade} onChange={(x) => setF({ ...f, grade: x.target.value })}><option value="">اختر…</option>{e.grades.map((l) => <option key={l}>{l}</option>)}</select></label>
          <label className="fld">التعليل<textarea className="inp" rows={4} value={f.reasoning} onChange={(x) => setF({ ...f, reasoning: x.target.value })} /></label>
          {err && <div className="msg err" role="alert">{err}</div>}
          <button className="btn pri" disabled={busy || !f.label || !f.grade}>{busy ? "يُسلَّم…" : "تسليم"}</button>
        </form>
      </div>
      <div className="side">
        {res && (
          <section className="card" aria-label="النتيجة">
            <h2>النتيجة: {Math.round(res.final_score)} / 100</h2>
            <div className="row"><span className="f">{res.feedback.label}</span></div>
            <div className="row"><span className="f">{res.feedback.grade}</span></div>
            <div className="row"><span className="f">{res.feedback.reasoning}{res.feedback.missed.length ? ` فاتك: ${res.feedback.missed.join("، ")}` : ""}</span></div>
            {res.feedback.hints && <div className="row"><span className="f">{res.feedback.hints}</span></div>}
            {res.trainer_score != null && <div className="msg">تصحيح المدرّب: {res.trainer_score}{res.trainer_note ? ` — ${res.trainer_note}` : ""}</div>}
          </section>
        )}
        {e.answer && (
          <section className="card" aria-label="الحل النموذجي">
            <h2>الحل النموذجي</h2>
            <p><b>{e.answer.label}</b> · درجة الدليل: <b>{e.answer.grade}</b></p>
            <p>{e.answer.explanation}</p>
          </section>
        )}
        {can("training.manage") && <Submissions id={id} />}
      </div>
    </div>
  );
}

function Submissions({ id }: { id: number }) {
  const [rows, setRows] = useState<Sub[]>([]);
  const load = () => api<Sub[]>(`/api/training/${id}/submissions`).then(setRows);
  useEffect(() => { load(); }, [id]);
  return (
    <section className="card">
      <h2>إجابات المتدربين ({rows.length})</h2>
      {rows.map((s) => <Regrade key={s.id} s={s} onDone={load} />)}
    </section>
  );
}

function Regrade({ s, onDone }: { s: Sub; onDone: () => void }) {
  const [score, setScore] = useState(String(s.final_score));
  const [note, setNote] = useState(s.trainer_note);
  return (
    <div className="row" style={{ flexDirection: "column", alignItems: "stretch" }}>
      <span><b>{s.user}</b> · {s.response.label} / {s.response.grade} · آلي {s.score}</span>
      <span className="mu" style={{ fontSize: 12 }}>{s.response.reasoning}</span>
      <div style={{ display: "flex", gap: 6 }}>
        <input className="inp" style={{ width: 80 }} value={score} onChange={(e) => setScore(e.target.value)} aria-label="درجة المدرّب" />
        <input className="inp" value={note} onChange={(e) => setNote(e.target.value)} placeholder="ملاحظة" aria-label="ملاحظة المدرّب" />
        <button className="btn sm" onClick={() => api(`/api/training/submissions/${s.id}/grade`, { method: "POST", body: { score: Number(score), note } }).then(onDone)}>حفظ</button>
      </div>
    </div>
  );
}

function NewExercise({ onDone }: { onDone: (id: number) => void }) {
  const [f, setF] = useState({ title: "", level: "مبتدئ", instructions: "", text: "", evidence: "", label: "", grade: "", explanation: "" });
  const [kp, setKp] = useState<string[]>([]);
  const [err, setErr] = useState("");
  const [busy, guard] = useSubmit();
  const go = (e: React.FormEvent) => { e.preventDefault(); return guard(async () => {
    setErr("");
    try {
      const r = await api<{ id: number }>("/api/training", { method: "POST", body: { title: f.title, level: f.level, instructions: f.instructions,
        material: { text: f.text, evidence: f.evidence.split("\n").map((x) => x.trim()).filter(Boolean) },
        answer: { label: f.label, grade: f.grade, key_points: kp.filter((x) => x.trim()), explanation: f.explanation } } });
      onDone(r.id);
    } catch (x) { setErr((x as Error).message); }
  }); };
  const L = VERDICT_LABELS, G = ["قاطع", "مؤشر قوي", "لا يكفي"];
  return (
    <form className="card" onSubmit={go} style={{ display: "flex", flexDirection: "column", gap: 6 }} aria-label="تمرين جديد">
      <h2>تمرين جديد</h2>
      <label className="fld">العنوان<input className="inp" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></label>
      <label className="fld">المستوى<select className="inp" value={f.level} onChange={(e) => setF({ ...f, level: e.target.value })}><option>مبتدئ</option><option>متوسط</option><option>متقدم</option></select></label>
      <label className="fld">التعليمات<input className="inp" value={f.instructions} onChange={(e) => setF({ ...f, instructions: e.target.value })} /></label>
      <label className="fld">المادة كما انتشرت<textarea className="inp" rows={4} value={f.text} onChange={(e) => setF({ ...f, text: e.target.value })} /></label>
      <label className="fld">الأدلة (سطر لكل دليل؛ تُخفى عن الطالب ويكشفها بنقاط)<textarea className="inp" rows={3} value={f.evidence} onChange={(e) => setF({ ...f, evidence: e.target.value })} /></label>
      <label className="fld">الحكم الصحيح<select className="inp" value={f.label} onChange={(e) => setF({ ...f, label: e.target.value })}><option value="">اختر…</option>{L.map((x) => <option key={x}>{x}</option>)}</select></label>
      <label className="fld">درجة الدليل<select className="inp" value={f.grade} onChange={(e) => setF({ ...f, grade: e.target.value })}><option value="">اختر…</option>{G.map((x) => <option key={x}>{x}</option>)}</select></label>
      <KeyPointsEditor value={kp} onChange={setKp} />
      <label className="fld">الحل النموذجي<textarea className="inp" rows={3} value={f.explanation} onChange={(e) => setF({ ...f, explanation: e.target.value })} /></label>
      {err && <div className="msg err">{err}</div>}
      <button className="btn pri" disabled={busy || !f.title || !f.label || !f.grade}>إنشاء</button>
    </form>
  );
}
