// الصفوف الدراسية: المدرّس ينشئ صفًا برمز انضمام، ويضع واجبات بمعايير تصحيح، ويصحّح التعليل، ويصدّر الدرجات.
// الطالب ينضم بالرمز، ويحل الواجبات، ويرى درجاته وملاحظات مدرّسه وحده، ويشارك في تحدي الأسبوع.
import { askConfirm } from "../../ui/confirm";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { BulkInvite, ClassBoard, ShowToClass } from "./ClassTools";
import { api } from "../../api";
import { ExportMenu } from "../../components/ExportMenu";
import { countAr, fmtDateTimeAr } from "../../lib/i18n";
import { DateField } from "../../ui/DateField";
import { LoadState, NotFound, useLoad, useSubmit } from "../../ui/LoadState";
import {
  AUTO_AR, DEFAULT_RUBRIC, dueIso, normalizeCode, resultPill, resultText, rubricError, rubricTotal, splitDue,
  type Criterion, type Result,
} from "./grading";
import { InvestigatePanel, MaterialPanel, type ExerciseView, type Steps } from "./parts";

type ClassRow = { id: number; name: string; teacher: string; students: number; archived: boolean; is_teacher: boolean; as_admin?: boolean; join_code?: string;
  cert_show_teacher?: boolean };
type AssignRow = { id: number; title: string; due_at: string | null; published: boolean; exercises: number; overdue: boolean; mine?: Result };
type Member = { user_id: number; name: string; email: string; joined_at: string; activated: boolean; has_name: boolean; role?: "student" | "observer"; role_ar?: string };
type ClassFull = ClassRow & { assignments: AssignRow[]; members?: Member[]; show_name?: boolean; my_role?: "student" | "observer" };
type ExRow = { id: number; title: string; level: string; published: boolean; scope: string; from_case: boolean; reviewed: boolean };
type ExView = ExerciseView & { id: number; title: string; level: string; instructions: string; released?: number;
  answer?: { label: string; grade: string; key_points: string[]; explanation: string } };
type Peer = { by: string; scores: Record<string, number>; comment: string };
type Mine = { id: number; exercise_id: number; response: { label: string; grade: string; reasoning: string; hints?: number; steps?: Steps }; late: boolean; submitted_at: string;
  graded: boolean; needs_regrade?: boolean; scores?: Record<string, number>; total?: number; comment?: string; peer?: Peer[] };
type AssignFull = { id: number; class_id: number; class_name: string; title: string; instructions: string; exercise_ids: number[]; rubric: Criterion[];
  rubric_total: number; due_at: string | null; published: boolean; overdue: boolean; is_teacher: boolean; labels: string[]; grades: string[];
  graded_count?: number; peer_review?: boolean;
  exercises: (ExView & { mine?: Mine | null })[]; result?: Result };

const STUDENTS = { one: "طالب", two: "طالبان", few: "طلاب", many: "طالبًا", zero: "لا طلاب" };
const ANSWERS = { one: "إجابة", two: "إجابتان", few: "إجابات", many: "إجابة", zero: "لا إجابات" };
const EXERCISES = { one: "تمرين", two: "تمرينان", few: "تمارين", many: "تمرينًا", zero: "لا تمارين" };
/** بعد «من»: «من تمرينين» لا «من تمرينان» */
const EXERCISES_GEN = { one: "تمرين", two: "تمرينين", few: "تمارين", many: "تمرينًا", zero: "لا تمارين" };
const fmt = (iso: string | null) => (iso ? fmtDateTimeAr(iso) : "دون موعد");

function Msg({ m }: { m: { k: "ok" | "err"; t: string } | null }) {
  return m ? <div className={`msg ${m.k}`} role={m.k === "err" ? "alert" : "status"}>{m.t}</div> : null;
}

// ---------- قائمة الصفوف ----------

export function Classes() {
  const nav = useNavigate();
  const l = useLoad(() => api<{ can_teach: boolean; teaching: ClassRow[]; enrolled: ClassRow[] }>("/api/classroom/classes"), []);
  const [qs] = useSearchParams();
  const [code, setCode] = useState(() => qs.get("code") ?? "");  // رمز QR المعروض في الحصة يفتح الصفحة والرمز مكتوب
  const [name, setName] = useState("");
  const [m, setM] = useState<{ k: "ok" | "err"; t: string } | null>(() => (qs.get("deleted")
    ? { k: "ok", t: "حُذف الصف مع واجباته. تستطيع استرجاعه من «المحذوفات» خلال 30 يومًا." } : null));
  const [busy, guard] = useSubmit();
  const join = (e: React.FormEvent) => { e.preventDefault(); return guard(async () => {
    setM(null);
    try {
      const c = await api<ClassRow & { my_role?: string }>("/api/classroom/join", { method: "POST", body: { code: normalizeCode(code) } });
      nav(`/training/classes/${c.id}${c.my_role === "observer" ? "?joined=observer" : "?joined=1"}`);
    }
    catch (x) { setM({ k: "err", t: (x as Error).message }); }
  }); };
  const create = (e: React.FormEvent) => { e.preventDefault(); return guard(async () => {
    setM(null);
    try { const c = await api<ClassRow>("/api/classroom/classes", { method: "POST", body: { name } }); nav(`/training/classes/${c.id}`); }
    catch (x) { setM({ k: "err", t: (x as Error).message }); }
  }); };
  const d = l.data;
  return (
    <div className="cols">
      <div className="grow" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <LoadState l={l} what="الصفوف" />
        {d && d.can_teach && (
          <section className="card" aria-labelledby="ct-h">
            <h2 id="ct-h">{d.teaching.some((c) => c.as_admin) ? "كل الصفوف" : "صفوفي التي أدرّسها"}</h2>
            {!d.teaching.length && <span className="mu">لا صفوف بعد. أنشئ أول صف، ثم أعطِ طلابك رمز الانضمام.</span>}
            {d.teaching.map((c) => (
              <div key={c.id} className="row">
                <span className="f"><Link to={`/training/classes/${c.id}`}><b>{c.name}</b></Link><br />
                  <span className="mu" style={{ fontSize: 14 }}>{countAr(c.students, STUDENTS)}{c.archived ? " · مؤرشف" : ""}{c.as_admin ? ` · المدرّس: ${c.teacher}` : ""}</span></span>
                {c.join_code && <span className="pill p-n" title="رمز الانضمام">الرمز: <b dir="ltr">{c.join_code}</b></span>}
              </div>
            ))}
          </section>
        )}
        {/* المدرّس والمدير دون صفوف ينضمون إليها: لا «اطلب الرمز من مدرّسك» */}
        {d && (!d.can_teach || d.enrolled.length > 0) && (
          <section className="card" aria-labelledby="ce-h">
            <h2 id="ce-h">{d.can_teach ? "صفوف انضممت إليها" : "صفوفي"}</h2>
            {!d.enrolled.length && <span className="mu">لم تنضم إلى صف بعد. اطلب رمز الانضمام من مدرّسك واكتبه هنا.</span>}
            {d.enrolled.map((c) => (
              <div key={c.id} className="row">
                <span className="f"><Link to={`/training/classes/${c.id}`}><b>{c.name}</b></Link><br /><span className="mu" style={{ fontSize: 14 }}>المدرّس: {c.teacher}</span></span>
              </div>
            ))}
          </section>
        )}
      </div>
      <div className="side" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <form className="card" onSubmit={join} aria-labelledby="jn-h">
          <h2 id="jn-h">انضم إلى صف</h2>
          <label className="fld">{d?.can_teach ? "رمز الانضمام (لتتابع صف زميل)" : "رمز الانضمام (من مدرّسك)"}
            <input className="inp" dir="ltr" value={code} onChange={(e) => setCode(e.target.value)} maxLength={20} autoComplete="off" placeholder="مثل: AB3K9Z" />
          </label>
          <button className="btn pri" disabled={busy || normalizeCode(code).length < 4}>{busy ? "يُنضم…" : "انضم"}</button>
        </form>
        {d?.can_teach && (
          <form className="card" onSubmit={create} aria-labelledby="nc-h">
            <h2 id="nc-h">صف جديد</h2>
            <label className="fld">اسم الصف<input className="inp" value={name} onChange={(e) => setName(e.target.value)} maxLength={200} placeholder="مثل: التحقق الرقمي — الشعبة 1" /></label>
            <button className="btn pri" disabled={busy || !name.trim()}>{busy ? "يُنشأ…" : "إنشاء الصف"}</button>
          </form>
        )}
        <Msg m={m} />
        <Invites onJoin={(id) => nav(`/training/classes/${id}`)} />
      </div>
    </div>
  );
}

type InvitesData = { invites: { id: number; class_name: string; teacher: string; created_at: string }[];
  admin: { id: number; email: string; class_name: string; teacher: string; created_at: string }[]; domains: string[] | null };

/** طلبات الانضمام التي وصلتني (أقبلها أو أعتذر)، وللمدير: حسابات متدرّبين يطلبها المدرّسون، ونطاقات البريد المسموح بها. */
function Invites({ onJoin }: { onJoin: (id: number) => void }) {
  const l = useLoad(() => api<InvitesData>("/api/classroom/invites"), []);
  const [dom, setDom] = useState<string | null>(null);
  const [m, setM] = useState<{ k: "ok" | "err"; t: string } | null>(null);
  const [busy, guard] = useSubmit();
  const d = l.data;
  if (!d || (!d.invites.length && !d.admin.length && d.domains === null)) return null;
  const answer = (id: number, accept: boolean) => guard(async () => {
    setM(null);
    try { const r = await api<{ class_id: number }>(`/api/classroom/invites/${id}/answer`, { method: "POST", body: { accept } }); if (accept) onJoin(r.class_id); else await l.reload(); }
    catch (x) { setM({ k: "err", t: (x as Error).message }); }
  });
  const decide = (id: number, accept: boolean) => guard(async () => {
    setM(null);
    try { await api(`/api/classroom/admin/invites/${id}`, { method: "POST", body: { accept } }); setM({ k: "ok", t: accept ? "أُنشئ حساب المتدرّب، وينتظر الطالب أن يقبل الدعوة." : "رُفض الطلب." }); await l.reload(); }
    catch (x) { setM({ k: "err", t: (x as Error).message }); }
  });
  const saveDom = () => guard(async () => {
    try { await api("/api/classroom/settings/domains", { method: "PUT", body: { domains: (dom ?? "").split(/[\s,،]+/).filter(Boolean) } }); setM({ k: "ok", t: "حُفظت النطاقات." }); setDom(null); await l.reload(); }
    catch (x) { setM({ k: "err", t: (x as Error).message }); }
  });
  return (
    <section className="card" aria-labelledby="inv-in-h">
      <h2 id="inv-in-h">دعوات</h2>
      {d.invites.map((i) => (
        <div key={i.id} className="row" style={{ flexWrap: "wrap" }}>
          <span className="f">دعاك <b>{i.teacher}</b> إلى صف «{i.class_name}»</span>
          <button type="button" className="btn sm pri" disabled={busy} onClick={() => answer(i.id, true)}>اقبل</button>
          <button type="button" className="btn sm" disabled={busy} onClick={() => answer(i.id, false)}>اعتذر</button>
        </div>
      ))}
      {d.admin.length > 0 && <h3 style={{ fontSize: 15 }}>حسابات يطلبها المدرّسون</h3>}
      {d.admin.map((i) => (
        <div key={i.id} className="row" style={{ flexWrap: "wrap" }}>
          <span className="f"><bdi dir="ltr">{i.email}</bdi><br /><span className="mu" style={{ fontSize: 14 }}>صف «{i.class_name}» · {i.teacher}</span></span>
          <button type="button" className="btn sm pri" disabled={busy} onClick={() => decide(i.id, true)}>وافق</button>
          <button type="button" className="btn sm" disabled={busy} onClick={() => decide(i.id, false)}>ارفض</button>
        </div>
      ))}
      {d.domains !== null && (
        <details>
          <summary>نطاقات بريد مسموح للمدرّسين ({d.domains.length})</summary>
          <span className="mu" style={{ fontSize: 14 }}>ينشئ المدرّس حساب متدرّب مباشرة لبريد من هذه النطاقات فقط (مثل school.edu.jo). غيرها ينتظر موافقتك.</span>
          <textarea className="inp" rows={2} dir="ltr" value={dom ?? d.domains.join(" ")} onChange={(e) => setDom(e.target.value)} aria-label="النطاقات المسموح بها" />
          <button type="button" className="btn sm" disabled={busy || dom === null} onClick={saveDom}>احفظ النطاقات</button>
        </details>
      )}
      <Msg m={m} />
    </section>
  );
}

// ---------- صف واحد ----------

export function ClassPage() {
  const { id = "" } = useParams();
  const l = useLoad(() => api<ClassFull>(`/api/classroom/classes/${id}`), [id], { notFound: true });
  const [qs] = useSearchParams();
  const joined = qs.get("joined");
  const [show, setShow] = useState(false);
  const [tab, setTab] = useState<"work" | "students" | "grades" | "challenge" | "analysis" | "board">(() => {
    const h = window.location.hash.slice(1);
    return h === "students" || h === "grades" || h === "challenge" || h === "analysis" || h === "board" ? h : "work";  // «#challenge» من الرئيسية
  });
  if (!/^\d+$/.test(id) || l.notFound) return <NotFound what="الصف" back="/training/classes" backLabel="كل الصفوف" />;
  const c = l.data;
  if (!c && l.error && /ليس من صفوفك|لمدرّسه فقط/.test(l.error)) return (
    <section className="card" role="alert" aria-labelledby="nyc-h">
      <h2 id="nyc-h">ليس صفك</h2>
      <p>هذا الصف ليس من صفوفك، فلا تظهر لك واجباته. إن أعطاك مدرّسه رمز الانضمام فاكتبه في صفحة الصفوف.</p>
      <Link className="btn pri" style={{ alignSelf: "flex-start" }} to="/training/classes">صفوفي</Link>
    </section>
  );
  if (!c) return <LoadState l={l} what="الصف" />;
  const tabs: [typeof tab, string][] = c.is_teacher
    ? [["work", "الواجبات"], ["board", "لوحة الحصة"], ["students", "الطلاب"], ["grades", "جدول الدرجات"], ["analysis", "تحليل الأسئلة"], ["challenge", "تحدي الأسبوع"]]
    : [["work", "الواجبات"], ["challenge", "تحدي الأسبوع"]];
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <section className="card">
        <span className="mu"><Link to="/training/classes">الصفوف</Link> › {c.is_teacher && !c.as_admin ? "أنت المدرّس" : `المدرّس: ${c.teacher}`}</span>
        <h2>{c.name}</h2>
        <span className="mu">{countAr(c.students, STUDENTS)}{c.archived ? " · مؤرشف: لا ينضم إليه أحد برمزه" : ""}</span>
        {c.as_admin && <div className="msg" role="note">أنت تطّلع على هذا الصف بصفتك مديرًا. رمز الانضمام عند مدرّسه.</div>}
        {joined === "observer" && <div className="msg" role="status" data-joined-observer>انضممت مراقبًا: تتابع الصف وواجباته، ولا تدخل الدرجات ولا لوحة التحدي. إن كنت طالبًا فاطلب من المدرّس أن يجعلك متدرّبًا.</div>}
        {joined === "1" && <div className="msg ok" role="status">انضممت إلى الصف. واجباته أدناه، ويصلك تنبيه بكل واجب جديد.</div>}
        {!c.is_teacher && c.my_role === "observer" && joined !== "observer" && <span className="pill p-n" style={{ alignSelf: "flex-start" }} title="تتابع الصف ولا تدخل الدرجات">أنت مراقب في هذا الصف</span>}
        {c.is_teacher && !c.as_admin && <CodeBox c={c} onDone={l.reload} onShow={() => setShow(true)} />}
        {show && c.join_code && <ShowToClass code={c.join_code} name={c.name} onClose={() => setShow(false)} />}
        {c.is_teacher && <ClassSettings c={c} onDone={l.reload} />}
      </section>
      <div className="tabs" role="tablist" aria-label="أقسام الصف">
        {tabs.map(([k, ar]) => <a key={k} href={`#${k}`} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""}
          onClick={(e) => { e.preventDefault(); setTab(k); }}>{ar}</a>)}
      </div>
      {tab === "work" && (c.is_teacher ? <TeacherWork c={c} onDone={l.reload} /> : <StudentWork c={c} />)}
      {tab === "students" && c.is_teacher && <Students c={c} onDone={l.reload} />}
      {tab === "board" && c.is_teacher && <ClassBoard cid={c.id} />}
      {tab === "grades" && c.is_teacher && <Gradebook cid={c.id} name={c.name} />}
      {tab === "analysis" && c.is_teacher && <Analysis cid={c.id} />}
      {tab === "challenge" && <Challenge c={c} onDone={l.reload} />}
    </div>
  );
}

function ClassSettings({ c, onDone }: { c: ClassFull; onDone: () => unknown }) {
  const [open, setOpen] = useState(false);
  const nav = useNavigate();
  const [name, setName] = useState(c.name);
  const [m, setM] = useState<{ k: "ok" | "err"; t: string } | null>(null);
  const [busy, guard] = useSubmit();
  const put = (body: object, ok: string) => guard(async () => {
    setM(null);
    try { await api(`/api/classroom/classes/${c.id}`, { method: "PUT", body }); setM({ k: "ok", t: ok }); await onDone(); }
    catch (x) { setM({ k: "err", t: (x as Error).message }); }
  });
  if (!open) return <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} onClick={() => setOpen(true)}>إعدادات الصف</button>;
  return (
    <form className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "flex-end" }} aria-label="إعدادات الصف"
      onSubmit={(e) => { e.preventDefault(); put({ name }, "حُفظ اسم الصف."); }}>
      <label className="fld" style={{ flex: "1 1 220px" }}>اسم الصف<input className="inp" value={name} maxLength={200} onChange={(e) => setName(e.target.value)} /></label>
      <button className="btn sm pri" disabled={busy || !name.trim() || name.trim() === c.name}>احفظ الاسم</button>
      <button type="button" className="btn sm" disabled={busy} onClick={async () => {
        if (!c.archived && !(await askConfirm({ message: "أرشفة الصف تمنع الانضمام إليه برمزه، وتبقى واجباته ودرجاته محفوظة.", ok: "أرشف الصف" }))) return;
        put({ archived: !c.archived }, c.archived ? "أُعيد الصف من الأرشيف." : "أُرشف الصف.");
      }}>{c.archived ? "أعده من الأرشيف" : "أرشف الصف"}</button>
      <button type="button" className="btn sm danger" disabled={busy} onClick={() => guard(async () => {
        if (!(await askConfirm({ title: "حذف الصف", danger: true, ok: "احذف الصف",
          message: "يُحذف الصف مع واجباته، ولا يراه الطلاب بعدها. يبقى 30 يومًا في «المحذوفات» (التدريب ← المحذوفات) وتستطيع استرجاعه بدرجاته، ثم يُحذف نهائيًا." }))) return;
        try { await api(`/api/classroom/classes/${c.id}`, { method: "DELETE" }); nav("/training/classes?deleted=1"); }
        catch (x) { setM({ k: "err", t: (x as Error).message }); }
      })}>احذف الصف</button>
      <label className="chk" style={{ flexBasis: "100%" }}><input type="checkbox" checked={!!c.cert_show_teacher} disabled={busy}
        onChange={(e) => put({ cert_show_teacher: e.target.checked }, e.target.checked ? "يظهر اسمك واسم الصف في شهادات طلابه." : "لا يظهر اسمك في الشهادات.")} />
        <span>اذكر اسمي واسم الصف في شهادات طلاب هذا الصف</span></label>
      <button type="button" className="btn sm" onClick={() => setOpen(false)}>أغلق</button>
      <Msg m={m} />
    </form>
  );
}

function CodeBox({ c, onDone, onShow }: { c: ClassFull; onDone: () => unknown; onShow: () => void }) {
  const [busy, guard] = useSubmit();
  const [copied, setCopied] = useState(false);
  return (
    <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
      <span>رمز الانضمام: <b dir="ltr" className="join-code">{c.join_code}</b></span>
      <button type="button" className="btn sm" onClick={() => navigator.clipboard?.writeText(c.join_code ?? "").then(() => setCopied(true))}>{copied ? "نُسخ" : "انسخ الرمز"}</button>
      <button type="button" className="btn sm pri" onClick={onShow} data-show-class-btn>اعرض للصف</button>
      <button type="button" className="btn sm" disabled={busy} onClick={() => guard(async () => {
        if (!(await askConfirm({ message: "رمز جديد يُبطل القديم. من لم ينضم بعد يحتاج الرمز الجديد.", ok: "أنشئ رمزًا جديدًا" }))) return;
        await api(`/api/classroom/classes/${c.id}/code`, { method: "POST" }); setCopied(false); await onDone();
      })}>رمز جديد</button>
    </div>
  );
}

function StudentWork({ c }: { c: ClassFull }) {
  return (
    <section className="card" aria-labelledby="sw-h">
      <h2 id="sw-h">{c.my_role === "observer" ? "واجبات الصف" : "واجباتي في هذا الصف"}</h2>
      {!c.assignments.length && <span className="mu">لا واجبات بعد. سيصلك تنبيه حين ينشر المدرّس واجبًا.</span>}
      {c.assignments.map((a) => (
        <div key={a.id} className="row">
          <span className="f"><Link to={`/training/assignments/${a.id}`}><b>{a.title}</b></Link><br />
            <span className="mu" style={{ fontSize: 14 }}>{countAr(a.exercises, EXERCISES)} · التسليم: {fmt(a.due_at)}</span></span>
          {c.my_role !== "observer" && <span className={`pill ${resultPill(a.mine)}`}>{resultText(a.mine)}</span>}
        </div>
      ))}
    </section>
  );
}

function TeacherWork({ c, onDone }: { c: ClassFull; onDone: () => unknown }) {
  const [open, setOpen] = useState(false);
  const nav = useNavigate();
  return (
    <div className="cols">
      <section className="card grow" aria-labelledby="tw-h">
        <h2 id="tw-h">الواجبات</h2>
        {!c.assignments.length && <span className="mu">لا واجبات بعد. اضغط «واجب جديد» واختر تمرينًا أو أكثر (من «التمارين» أو من «حالات للتدريب»)، ثم انشره لطلابك.</span>}
        {c.assignments.map((a) => (
          <div key={a.id} className="row">
            <span className="f"><Link to={`/training/assignments/${a.id}`}><b>{a.title}</b></Link><br />
              <span className="mu" style={{ fontSize: 14 }}>{countAr(a.exercises, EXERCISES)} · التسليم: {fmt(a.due_at)}</span></span>
            <span className={`pill ${a.published ? "p-ok" : "p-n"}`}>{a.published ? (a.overdue ? "انتهى موعده" : "منشور") : "مسودة"}</span>
          </div>
        ))}
        {!open && <button type="button" className="btn pri" style={{ alignSelf: "flex-start" }} onClick={() => setOpen(true)}>واجب جديد</button>}
      </section>
      {open && <AssignmentEditor cid={c.id} onDone={(id) => { setOpen(false); onDone(); nav(`/training/assignments/${id}`); }} onCancel={() => setOpen(false)} />}
    </div>
  );
}

// ---------- محرر الواجب ----------

export function AssignmentEditor({ cid, a, onDone, onCancel }: { cid: number; a?: AssignFull; onDone: (id: number) => void; onCancel: () => void }) {
  const ex = useLoad(() => api<ExRow[]>("/api/classroom/exercises"), []);
  const [d0, t0] = splitDue(a?.due_at ?? null);
  const [f, setF] = useState({ title: a?.title ?? "", instructions: a?.instructions ?? "", day: d0, time: t0 });
  const [ids, setIds] = useState<number[]>(a?.exercise_ids ?? []);
  const [rubric, setRubric] = useState<Criterion[]>(a?.rubric ?? DEFAULT_RUBRIC);
  const [peer, setPeer] = useState(!!a?.peer_review);
  const tpl = useLoad(() => api<Record<string, { name: string; rubric: Criterion[] }>>("/api/classroom/rubric-templates").catch(() => ({})), []);
  const [m, setM] = useState<{ k: "ok" | "err"; t: string } | null>(null);
  const [busy, guard] = useSubmit();
  const usable = (ex.data ?? []).filter((e) => e.published);
  const rErr = rubricError(rubric);
  const save = (e: React.FormEvent) => { e.preventDefault(); return guard(async () => {
    setM(null);
    const body = { title: f.title, instructions: f.instructions, exercise_ids: ids, rubric, due_at: dueIso(f.day, f.time), peer_review: peer };
    if (a && (a.graded_count ?? 0) > 0 && JSON.stringify(a.rubric) !== JSON.stringify(rubric)
      && !(await askConfirm({ title: "تغيير معايير التصحيح", message: `صُحّحت ${countAr(a.graded_count ?? 0, ANSWERS)} من قبل. تغيير المعايير يعيد التصحيح الآلي، والمعيار اليدوي الجديد يحتاج تصحيحك. `
        + "تبقى الإجابات مقفلة ودرجاتها السابقة ظاهرة للطلاب مع «يُعاد التصحيح» حتى تكمل.", ok: "غيّر المعايير" }))) return;
    try {
      const r = a ? await api<{ id: number }>(`/api/classroom/assignments/${a.id}`, { method: "PUT", body })
        : await api<{ id: number }>(`/api/classroom/classes/${cid}/assignments`, { method: "POST", body });
      onDone(r.id);
    } catch (x) { setM({ k: "err", t: (x as Error).message }); }
  }); };
  const setC = (i: number, patch: Partial<Criterion>) => setRubric(rubric.map((c, j) => (j === i ? { ...c, ...patch } : c)));
  return (
    <form className="card side wide-side" onSubmit={save} aria-labelledby="ae-h" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      <h2 id="ae-h">{a ? "تعديل الواجب" : "واجب جديد"}</h2>
      <label className="fld">العنوان<input className="inp" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} maxLength={300} /></label>
      <label className="fld">تعليمات للطلاب (اختياري)<textarea className="inp" rows={2} value={f.instructions} onChange={(e) => setF({ ...f, instructions: e.target.value })} /></label>
      <DateField label="موعد التسليم" value={f.day} onChange={(v) => setF({ ...f, day: v })} hint="دون موعد" />
      {f.day && <label className="fld">الساعة<input className="inp" type="time" value={f.time} onChange={(e) => setF({ ...f, time: e.target.value })} /></label>}
      <fieldset className="pick">
        <legend><b>التمارين المختارة: {ids.length}</b></legend>
        <LoadState l={ex} what="التمارين" />
        {ex.data && !usable.length && <span className="mu">لا تمارين منشورة. أضف تمرينًا من «حالات للتدريب».</span>}
        <div className="pick-list">
          {usable.map((e) => (
            <label key={e.id} className="chk">
              <input type="checkbox" checked={ids.includes(e.id)} onChange={(x) => setIds(x.target.checked ? [...ids, e.id] : ids.filter((i) => i !== e.id))} />
              <span>{e.title} <span className="mu">· {e.level}{e.scope === "class" ? " · للصفوف فقط" : ""}{e.from_case ? " · من حالة حقيقية" : ""}</span></span>
            </label>
          ))}
        </div>
        {ids.some((i) => usable.find((e) => e.id === i)?.scope === "open") &&
          <span className="mu" style={{ fontSize: 13 }}>تنبيه: التمرين العام يراه الطلاب في «التمارين» أيضًا، وقد يرون حله النموذجي هناك قبل التسليم.</span>}
      </fieldset>
      <fieldset className="pick">
        <legend><b>معايير التصحيح (المجموع {rubricTotal(rubric)})</b></legend>
        {rubric.map((c, i) => (
          <div key={i} className="rubric-row">
            <input className="inp" aria-label={`اسم المعيار ${i + 1}`} value={c.name} onChange={(e) => setC(i, { name: e.target.value })} maxLength={80} />
            <input className="inp num" aria-label={`الدرجة القصوى للمعيار ${i + 1}`} type="number" min={1} max={100} value={c.max} onChange={(e) => setC(i, { max: Number(e.target.value) })} />
            <select className="inp" aria-label={`طريقة تصحيح المعيار ${i + 1}`} value={c.auto ?? ""} onChange={(e) => setC(i, { auto: (e.target.value || null) as Criterion["auto"] })}>
              <option value="">يدوي: يصحّحه المدرّس</option>
              <option value="verdict">{AUTO_AR.verdict}</option>
              <option value="evidence">{AUTO_AR.evidence}</option>
              <option value="steps">{AUTO_AR.steps}</option>
            </select>
            <button type="button" className="btn sm" aria-label={`احذف المعيار ${i + 1}`} disabled={rubric.length < 2} onClick={() => setRubric(rubric.filter((_, j) => j !== i))}>حذف</button>
          </div>
        ))}
        <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} disabled={rubric.length >= 8}
          onClick={() => setRubric([...rubric, { name: "", max: 10, auto: null }])}>أضف معيارًا</button>
        {rErr && <span className="field-err">{rErr}</span>}
        {tpl.data && Object.keys(tpl.data).length > 0 && (
          <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
            <span className="mu" style={{ fontSize: 14 }}>معايير جاهزة:</span>
            {Object.entries(tpl.data).map(([k, v]) => <button key={k} type="button" className="btn sm" onClick={() => setRubric(v.rubric.map((c) => ({ ...c })))}>{v.name}</button>)}
          </div>
        )}
        {a && (a.graded_count ?? 0) > 0 && <span className="mu" style={{ fontSize: 13 }}>صُحّحت {countAr(a.graded_count ?? 0, ANSWERS)} في هذا الواجب. إن غيّرت المعايير تبقى مصحّحة بدرجتها السابقة، وتُعلَّم «يُعاد التصحيح» إن أضفت معيارًا يدويًا.</span>}
      </fieldset>
      <label className="chk"><input type="checkbox" checked={peer} onChange={(e) => setPeer(e.target.checked)} />
        <span>تقييم الزملاء: يقيّم كل طالب تعليل زميلين بالمعايير اليدوية، دون أن يعرف أحدهما الآخر. تقييمهم يراه المدرّس ويبقى القرار له.</span></label>
      <Msg m={m} />
      <div className="row" style={{ gap: 8 }}>
        <button className="btn pri" disabled={busy || !f.title.trim() || !ids.length || !!rErr}>{busy ? "يُحفظ…" : "حفظ"}</button>
        <button type="button" className="btn" onClick={onCancel}>إلغاء</button>
      </div>
    </form>
  );
}

// ---------- الطلاب ----------

function inviteUrl(token: string) {
  return `${window.location.origin}/invite?token=${token}`;
}

function CopyLink({ link }: { link: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="fld">
      <span>رابط الدعوة (صالح سبعة أيام)</span>
      <div className="row" style={{ gap: 6 }}>
        <input className="inp f" dir="ltr" readOnly value={link} onFocus={(e) => e.target.select()} aria-label="رابط الدعوة" />
        <button type="button" className="btn sm pri" onClick={() => navigator.clipboard?.writeText(link).then(() => setCopied(true), () => setCopied(false))}>
          {copied ? "نُسخ" : "انسخ الرابط"}</button>
      </div>
    </div>
  );
}

function Students({ c, onDone }: { c: ClassFull; onDone: () => unknown }) {
  const [f, setF] = useState({ email: "", full_name: "" });
  const [m, setM] = useState<{ k: "ok" | "err"; t: string } | null>(null);
  const [link, setLink] = useState("");
  const [links, setLinks] = useState<Record<number, string>>({});
  const [busy, guard] = useSubmit();
  const inv = useLoad(() => api<{ invites: { id: number; email: string; status: string; status_ar: string; link?: string }[] }>(`/api/classroom/classes/${c.id}/invites`), [c.id]);
  const invite = (e: React.FormEvent) => { e.preventDefault(); return guard(async () => {
    setM(null); setLink("");
    try {
      const r = await api<{ message: string; invite: { link?: string } }>(`/api/classroom/classes/${c.id}/invite`, { method: "POST", body: f });
      if (r.invite.link) setLink(window.location.origin + r.invite.link);
      setM({ k: "ok", t: r.message });
      setF({ email: "", full_name: "" });
      await inv.reload();
    } catch (x) { setM({ k: "err", t: (x as Error).message }); }
  }); };
  const setRole = (uid: number, role: "student" | "observer") => guard(async () => {
    setM(null);
    try { await api(`/api/classroom/classes/${c.id}/members/${uid}`, { method: "PUT", body: { role } }); await onDone(); }
    catch (x) { setM({ k: "err", t: (x as Error).message }); }
  });
  const newLink = (uid: number) => guard(async () => {
    setM(null);
    try {
      const r = await api<{ invite_token: string }>(`/api/classroom/classes/${c.id}/members/${uid}/invite-link`, { method: "POST" });
      setLinks((x) => ({ ...x, [uid]: inviteUrl(r.invite_token) }));
    } catch (x) { setM({ k: "err", t: (x as Error).message }); }
  });
  const remove = (uid: number, name: string) => guard(async () => {
    if (!(await askConfirm({ message: `إخراج ${name} من الصف؟ تبقى إجاباته محفوظة، ويعود إن انضم بالرمز.`, ok: "أخرجه من الصف", danger: true }))) return;
    await api(`/api/classroom/classes/${c.id}/members/${uid}`, { method: "DELETE" });
    await onDone();
  });
  const waiting = c.members?.filter((s) => !s.activated).length ?? 0;
  return (
    <div className="cols">
      <section className="card grow" aria-labelledby="st-h">
        <h2 id="st-h">الطلاب ({c.members?.length ?? 0})</h2>
        {waiting > 0 && <span className="mu" style={{ fontSize: 14 }}>{countAr(waiting, STUDENTS)} لم يفعّل حسابه بعد. أنشئ له رابطًا جديدًا إن ضاع الرابط الأول أو انتهى.</span>}
        {!c.members?.length && <span className="mu">لا طلاب بعد. أعطهم رمز الانضمام، أو ادعُهم بالبريد.</span>}
        {c.members?.map((s) => (
          <div key={s.user_id} className="row" style={{ flexWrap: "wrap" }}>
            <span className="f"><b>{s.name}</b>{!s.activated && <span className="pill p-warn" style={{ marginInlineStart: 6 }}>لم يفعّل حسابه بعد</span>}
              {s.role === "observer" && <span className="pill p-n" style={{ marginInlineStart: 6 }} title="يتابع الصف ولا يدخل الدرجات ولا لوحة التحدي">مراقب</span>}<br />
              <span className="mu" style={{ fontSize: 14 }} dir="ltr">{s.email}</span></span>
            <button type="button" className="btn sm" disabled={busy} onClick={() => setRole(s.user_id, s.role === "observer" ? "student" : "observer")}>
              {s.role === "observer" ? "اجعله متدرّبًا" : "اجعله مراقبًا"}</button>
            {!s.activated && <button type="button" className="btn sm" disabled={busy} onClick={() => newLink(s.user_id)}>{links[s.user_id] ? "أنشئ رابطًا آخر" : "أنشئ رابط دعوة جديدًا"}</button>}
            <button type="button" className="btn sm" disabled={busy} onClick={() => remove(s.user_id, s.name)}>إخراج</button>
            {links[s.user_id] && <div style={{ flexBasis: "100%" }}><CopyLink link={links[s.user_id]} /></div>}
          </div>
        ))}
      </section>
      <div className="side" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <form className="card" onSubmit={invite} aria-labelledby="inv-h">
        <h2 id="inv-h">ادعُ طالبًا بالبريد</h2>
        <span className="mu" style={{ fontSize: 14 }}>لا يُضاف أحد دون موافقته: صاحب الحساب يجد الدعوة ويقبلها أو يعتذر، والبريد الجديد يُنشأ له حساب متدرّب لنطاق يسمح به المدير أو بعد موافقته. ترسل الرابط أنت؛ البرنامج لا يرسل بريدًا.</span>
        <label className="fld">البريد<input className="inp" dir="ltr" type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></label>
        <label className="fld">الاسم (اختياري، ويستطيع الطالب كتابته عند التفعيل)<input className="inp" value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></label>
        <button className="btn pri" disabled={busy || !f.email.includes("@")}>{busy ? "يُدعى…" : "ادعُ إلى الصف"}</button>
        <Msg m={m} />
        {link && <CopyLink link={link} />}
        {!!inv.data?.invites.length && (
          <details>
            <summary>الدعوات ({inv.data.invites.length})</summary>
            {inv.data.invites.map((i) => (
              <div key={i.id} className="row" style={{ flexWrap: "wrap" }}>
                <span className="f" dir="ltr">{i.email}</span><span className="pill p-n">{i.status_ar}</span>
                {i.link && <button type="button" className="btn sm" onClick={() => setLink(window.location.origin + i.link)}>الرابط</button>}
              </div>
            ))}
          </details>
        )}
      </form>
      <BulkInvite cid={c.id} className={c.name} onDone={async () => { await inv.reload(); await onDone(); }} />
      </div>
    </div>
  );
}

// ---------- جدول الدرجات ----------

type GB = { class_name: string; assignments: { id: number; title: string; due_at: string | null }[];
  rows: { user_id: number; name: string; email: string; average: number | null; average_note?: string; cells: Record<string, Result> }[] };

function Gradebook({ cid, name }: { cid: number; name: string }) {
  const l = useLoad(() => api<GB>(`/api/classroom/classes/${cid}/gradebook`), [cid]);
  const d = l.data;
  return (
    <section className="card" aria-labelledby="gb-h">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h2 id="gb-h">جدول الدرجات</h2>
        <ExportMenu href={`/api/classroom/classes/${cid}/gradebook/export`} title={`درجات صف ${name}`} formats={["xlsx", "print", "csv"]} />
      </div>
      <span className="mu" style={{ fontSize: 14 }}>الدرجة من 100 لكل واجب صُحّح كله. الواجب الذي انتهى موعده دون تسليم يُحسب في المعدل صفرًا. المراقبون لا يظهرون هنا. يراها المدرّس وحده؛ كل طالب يرى درجاته فقط.</span>
      <LoadState l={l} what="الدرجات" />
      {d && !d.rows.length && <span className="mu">لا طلاب في الصف بعد.</span>}
      {d && !!d.rows.length && (
        <div className="tw">
          <table>
            <thead><tr><th scope="col">الطالب</th>{d.assignments.map((a) => <th key={a.id} scope="col"><Link to={`/training/assignments/${a.id}`}>{a.title}</Link></th>)}<th scope="col">المعدل</th></tr></thead>
            <tbody>
              {d.rows.map((r) => (
                <tr key={r.user_id}>
                  <th scope="row">{r.name}</th>
                  {d.assignments.map((a) => { const x = r.cells[String(a.id)]; return <td key={a.id}><span className={`pill ${resultPill(x)}`}>{resultText(x)}</span></td>; })}
                  <td><b>{r.average != null ? r.average : "—"}</b>{r.average_note && <><br /><span className="mu" style={{ fontSize: 13 }}>{r.average_note}</span></>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

// ---------- الواجب ----------

export function AssignmentPage() {
  const { id = "" } = useParams();
  const l = useLoad(() => api<AssignFull>(`/api/classroom/assignments/${id}`), [id], { notFound: true });
  if (!/^\d+$/.test(id) || l.notFound) return <NotFound what="الواجب" back="/training/classes" backLabel="الصفوف" />;
  const a = l.data;
  if (!a) return <LoadState l={l} what="الواجب" />;
  return a.is_teacher ? <TeacherAssignment a={a} reload={l.reload} /> : <StudentAssignment a={a} reload={l.reload} />;
}

function Head({ a }: { a: AssignFull }) {
  return (
    <section className="card">
      <span className="mu"><Link to={`/training/classes/${a.class_id}`}>{a.class_name}</Link> › واجب</span>
      <h2>{a.title}</h2>
      <span className="mu">التسليم: {fmt(a.due_at)}{a.overdue ? " (انتهى الموعد: التسليم الآن يُعلَّم متأخرًا)" : ""} · {countAr(a.exercises.length, EXERCISES)}</span>
      {a.instructions && <p>{a.instructions}</p>}
      <details><summary>معايير التصحيح (من {a.rubric_total})</summary>
        <ul>{a.rubric.map((c) => <li key={c.key}>{c.name}: {c.max}{c.auto ? ` (${AUTO_AR[c.auto]})` : " (يصحّحه المدرّس)"}</li>)}</ul>
      </details>
    </section>
  );
}

function StudentAssignment({ a, reload }: { a: AssignFull; reload: () => unknown }) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <Head a={a} />
      {a.result && <div className={`msg ${a.result.status === "graded" ? "ok" : ""}`} role="status">نتيجتك: {resultText(a.result)} · سلّمت {a.result.answered} من {a.result.total}</div>}
      {a.exercises.map((e, i) => <StudentExercise key={e.id} n={i + 1} a={a} e={e} onDone={reload} />)}
      {a.peer_review !== false && <PeerTasks a={a} />}
    </div>
  );
}

function StudentExercise({ n, a, e, onDone }: { n: number; a: AssignFull; e: AssignFull["exercises"][number]; onDone: () => unknown }) {
  const mine = e.mine;
  const [f, setF] = useState({ label: mine?.response.label ?? "", grade: mine?.response.grade ?? "", reasoning: mine?.response.reasoning ?? "" });
  const [steps, setSteps] = useState<Steps>(mine?.response.steps ?? {});
  const [m, setM] = useState<{ k: "ok" | "err"; t: string } | null>(null);
  const [busy, guard] = useSubmit();
  const locked = !!mine?.graded || !!mine?.needs_regrade || (a.overdue && !!mine);
  const submit = (ev: React.FormEvent) => { ev.preventDefault(); return guard(async () => {
    setM(null);
    try {
      const r = await api<Mine>(`/api/classroom/assignments/${a.id}/answers`, { method: "POST", body: { exercise_id: e.id, ...f, steps: e.investigate?.length ? steps : null } });
      setM({ k: "ok", t: r.late ? "سُلّمت إجابتك بعد الموعد، فعُلّمت متأخرة." : "سُلّمت إجابتك. يمكنك تعديلها حتى الموعد أو حتى يصحّحها المدرّس." });
      await onDone();
    } catch (x) { setM({ k: "err", t: (x as Error).message }); }
  }); };
  return (
    <section className="card" aria-labelledby={`se-${e.id}`}>
      <h3 id={`se-${e.id}`}>{n}. {e.title} <span className="mu" style={{ fontSize: 14 }}>· {e.level}</span></h3>
      {e.instructions && <p>{e.instructions}</p>}
      <MaterialPanel e={e} hintUrl={`/api/classroom/assignments/${a.id}/hint`} hintBody={{ exercise_id: e.id }} onHint={() => onDone()} done={!!mine} />
      <InvestigatePanel e={e} steps={steps} onChange={setSteps} readOnly={locked} />
      <form onSubmit={submit} className="answer-form">
        <label className="fld">الحكم<select className="inp" value={f.label} disabled={locked} onChange={(x) => setF({ ...f, label: x.target.value })}><option value="">اختر…</option>{a.labels.map((x) => <option key={x}>{x}</option>)}</select></label>
        <label className="fld">درجة الدليل<select className="inp" value={f.grade} disabled={locked} onChange={(x) => setF({ ...f, grade: x.target.value })}><option value="">اختر…</option>{a.grades.map((x) => <option key={x}>{x}</option>)}</select></label>
        <label className="fld">التعليل: كيف وصلت إلى الحكم؟<textarea className="inp" rows={4} maxLength={5000} value={f.reasoning} disabled={locked} onChange={(x) => setF({ ...f, reasoning: x.target.value })} /></label>
        {!locked && <button className="btn pri" disabled={busy || !f.label || !f.grade}>{busy ? "يُسلَّم…" : mine ? "حدّث إجابتك" : "سلّم الإجابة"}</button>}
        <Msg m={m} />
      </form>
      {mine && !mine.graded && <span className="pill p-warn" style={{ alignSelf: "flex-start" }}>سُلّمت {fmtDateTimeAr(mine.submitted_at)}{mine.late ? " · متأخر" : ""} · بانتظار التصحيح</span>}
      {mine?.graded && (
        <div className="msg ok" aria-label="تصحيح المدرّس">
          {mine.needs_regrade && <span className="pill p-warn" style={{ alignSelf: "flex-start" }}>يُعاد التصحيح: أضاف المدرّس معيارًا، وهذه درجتك السابقة حتى يكمل</span>}
          <b>درجتك: {mine.total} من {a.rubric_total}</b>
          <ul>{a.rubric.map((c) => <li key={c.key}>{c.name}: {mine.scores?.[c.key!] ?? 0} من {c.max}</li>)}</ul>
          {mine.comment && <p>ملاحظة المدرّس: {mine.comment}</p>}
          {!!mine.response.hints && <p className="mu">كشفت {countAr(mine.response.hints, { one: "دليلًا", two: "دليلين", few: "أدلة", many: "دليلًا" }).replace("دليلًا واحد", "دليلًا واحدًا")} بنفسك: خُصم 5٪ عن كل دليل.</p>}
          {!!mine.peer?.length && <div><b>ملاحظات الزملاء</b><ul>{mine.peer.map((p, i) => <li key={i}>{p.by}: {p.comment || "دون ملاحظة"}</li>)}</ul></div>}
        </div>
      )}
      {e.answer && (
        <details open={mine?.graded}><summary>الحل النموذجي</summary>
          <p><b>{e.answer.label}</b> · درجة الدليل: <b>{e.answer.grade}</b></p><p style={{ whiteSpace: "pre-wrap" }}>{e.answer.explanation}</p>
        </details>
      )}
    </section>
  );
}

type TAns = Mine & { user_id: number; student: string; auto: Record<string, number> };

type PeerTask = { answer_id: number; label: string; exercise: string; material: string; response: { label: string; grade: string; reasoning: string };
  mine: { scores: Record<string, number>; comment: string } | null };

/** تقييم الزملاء: تعليلان من تعليلات الزملاء دون أسمائهم، بمعايير الواجب اليدوية. */
function PeerTasks({ a }: { a: AssignFull }) {
  const l = useLoad(() => api<{ tasks: PeerTask[]; rubric: Criterion[]; need_submit: boolean }>(`/api/classroom/assignments/${a.id}/peer`).catch(() => null), [a.id]);
  const d = l.data;
  if (!d) return null;
  return (
    <section className="card" aria-labelledby="peer-h">
      <h2 id="peer-h">قيّم زملاءك</h2>
      {d.need_submit ? <span className="mu">سلّم إجابتك أولًا، ثم تظهر هنا تعليلات زميلين لتقيّمها.</span>
        : !d.tasks.length ? <span className="mu">لا تعليلات زملاء بعد.</span>
        : d.tasks.map((t) => <PeerForm key={t.answer_id} t={t} rubric={d.rubric} />)}
    </section>
  );
}

function PeerForm({ t, rubric }: { t: PeerTask; rubric: Criterion[] }) {
  const [scores, setScores] = useState<Record<string, string>>(() => Object.fromEntries(rubric.map((c) => [c.key!, t.mine?.scores[c.key!] != null ? String(t.mine.scores[c.key!]) : ""])));
  const [comment, setComment] = useState(t.mine?.comment ?? "");
  const [m, setM] = useState<{ k: "ok" | "err"; t: string } | null>(null);
  const [busy, guard] = useSubmit();
  const save = (e: React.FormEvent) => { e.preventDefault(); return guard(async () => {
    try { await api(`/api/classroom/peer/${t.answer_id}`, { method: "POST", body: { scores: Object.fromEntries(Object.entries(scores).filter(([, v]) => v !== "").map(([k, v]) => [k, Number(v)])), comment } });
      setM({ k: "ok", t: "حُفظ تقييمك." }); }
    catch (x) { setM({ k: "err", t: (x as Error).message }); }
  }); };
  return (
    <form className="grade-form" onSubmit={save} aria-label={`تقييم ${t.label}`}>
      <b>{t.label} · {t.exercise}</b>
      <div className="mu" style={{ fontSize: 14 }}>حكمه: <b>{t.response.label}</b> · درجة الدليل: <b>{t.response.grade}</b></div>
      <blockquote className="reasoning">{t.response.reasoning}</blockquote>
      <div className="score-grid">
        {rubric.map((c) => <label key={c.key} className="fld">{c.name} (من {c.max})
          <input className="inp num" type="number" min={0} max={c.max} step="0.5" value={scores[c.key!]} onChange={(e) => setScores({ ...scores, [c.key!]: e.target.value })} /></label>)}
      </div>
      <label className="fld">ملاحظة لزميلك (لا يرى اسمك)<textarea className="inp" rows={2} maxLength={2000} value={comment} onChange={(e) => setComment(e.target.value)} /></label>
      <div className="row" style={{ gap: 8 }}><button className="btn sm pri" disabled={busy}>احفظ التقييم</button><Msg m={m} /></div>
    </form>
  );
}

type AnalysisData = { students: number;
  lessons: { key: string; title: string; questions: { n: number; concept: string; answered: number; first_try_pct: number | null; common_wrong: { choice: string; question: string; n: number } | null }[] }[];
  exercises: { assignment: string; exercise: string; exercise_id: number; answered: number; verdict_pct: number | null; grade_pct: number | null; correct: string;
    common_wrong: { label: string; n: number } | null }[] };

/** تحليل الأسئلة للمدرّس: أين يخطئ الطلاب أكثر، وبأي خيار. */
function Analysis({ cid }: { cid: number }) {
  const l = useLoad(() => api<AnalysisData>(`/api/classroom/classes/${cid}/analysis`), [cid]);
  const d = l.data;
  return (
    <section className="card" aria-labelledby="an-h">
      <h2 id="an-h">تحليل الأسئلة</h2>
      <span className="mu" style={{ fontSize: 14 }}>نسبة من أصاب من أول محاولة، وأكثر خيار خاطئ اختاره الطلاب. الأسئلة التي يخطئ فيها كثيرون تستحق شرحًا في الصف.</span>
      <LoadState l={l} what="التحليل" />
      {d && (
        <div className="tw">
          <table>
            <thead><tr><th scope="col">الدرس أو التمرين</th><th scope="col">السؤال</th><th scope="col">أجاب</th><th scope="col">أصاب من أول محاولة</th><th scope="col">أكثر خطأ</th></tr></thead>
            <tbody>
              {d.lessons.flatMap((ls) => ls.questions.map((q) => (
                <tr key={`${ls.key}-${q.n}`}><th scope="row">{ls.title}</th><td>{q.n}. {q.concept}</td><td>{q.answered}</td>
                  <td>{q.first_try_pct == null ? "—" : `${q.first_try_pct}٪`}</td><td>{q.common_wrong ? `«${q.common_wrong.choice}» (${q.common_wrong.n})` : "—"}</td></tr>
              )))}
              {d.exercises.map((x) => (
                <tr key={`e-${x.assignment}-${x.exercise_id}`}><th scope="row">{x.assignment}</th><td>{x.exercise}</td><td>{x.answered}</td>
                  <td>{x.verdict_pct == null ? "—" : `الحكم ${x.verdict_pct}٪ · الدليل ${x.grade_pct}٪`}</td>
                  <td>{x.common_wrong ? `«${x.common_wrong.label}» بدل «${x.correct}» (${x.common_wrong.n})` : "—"}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function TeacherAssignment({ a, reload }: { a: AssignFull; reload: () => unknown }) {
  const [edit, setEdit] = useState(false);
  const nav = useNavigate();
  const [rows, setRows] = useState<{ answers: TAns[]; students: { user_id: number; name: string }[] } | null>(null);
  const [m, setM] = useState<{ k: "ok" | "err"; t: string } | null>(null);
  const [busy, guard] = useSubmit();
  const load = () => api<{ answers: TAns[]; students: { user_id: number; name: string }[] }>(`/api/classroom/assignments/${a.id}/answers`).then(setRows);
  useEffect(() => { load(); }, [a.id]);
  const publish = () => guard(async () => {
    const go = (confirm_past: boolean) => api<{ notified: number }>(`/api/classroom/assignments/${a.id}/publish`, { method: "POST", body: { confirm_past } });
    try {
      let r: { notified: number };
      try { r = await go(false); }
      catch (x) {
        const msg = (x as Error).message;
        if (!/مضى/.test(msg) || !(await askConfirm({ title: "موعد التسليم مضى", message: msg, ok: "انشر كما هو", cancel: "عدّل الموعد" }))) throw x;
        r = await go(true);
      }
      setM({ k: "ok", t: r.notified ? `نُشر الواجب، ووصل تنبيه إلى ${countAr(r.notified, STUDENTS)}.` : "نُشر الواجب. لا طلاب في الصف بعد، فلم يصل تنبيه لأحد؛ يرونه حين ينضمون." }); await reload();
    } catch (x) { setM({ k: "err", t: (x as Error).message }); }
  });
  const release = (eid: number, count: number) => guard(async () => {
    try { await api(`/api/classroom/assignments/${a.id}/release`, { method: "POST", body: { exercise_id: eid, count } }); setM({ k: "ok", t: "كُشف الدليل للصف." }); await reload(); }
    catch (x) { setM({ k: "err", t: (x as Error).message }); }
  });
  const byStudent = new Map<number, TAns[]>();
  rows?.answers.forEach((x) => byStudent.set(x.user_id, [...(byStudent.get(x.user_id) ?? []), x]));
  const titles = new Map(a.exercises.map((e) => [e.id, e]));
  return (
    <div className="cols">
      <div className="grow" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <Head a={a} />
        <div className="row" style={{ gap: 8 }}>
          {!a.published && <button type="button" className="btn pri" disabled={busy} onClick={publish}>انشر الواجب للطلاب</button>}
          {a.published && <span className="pill p-ok">منشور</span>}
          <button type="button" className="btn" onClick={() => setEdit(!edit)}>{edit ? "أغلق التعديل" : "عدّل الواجب ومعاييره"}</button>
          <button type="button" className="btn danger" disabled={busy} onClick={() => guard(async () => {
            if (!(await askConfirm({ title: "حذف الواجب", danger: true, ok: "احذف الواجب",
              message: "يختفي الواجب وإجاباته ودرجاته من الصف وجدول الدرجات. يبقى 30 يومًا في «المحذوفات» وتستطيع استرجاعه كما هو، ثم يُحذف نهائيًا." }))) return;
            try { await api(`/api/classroom/assignments/${a.id}`, { method: "DELETE" }); nav(`/training/classes/${a.class_id}`); }
            catch (x) { setM({ k: "err", t: (x as Error).message }); }
          })}>احذف الواجب</button>
        </div>
        <Msg m={m} />
        {a.exercises.some((e) => (e.evidence_total ?? 0) > 0) && (
          <section className="card" aria-labelledby="rel-h">
            <h2 id="rel-h">الأدلة خطوة بعد خطوة</h2>
            <span className="mu" style={{ fontSize: 14 }}>يرى الطلاب المادة كما انتشرت وحدها. اكشف لهم الأدلة واحدًا بعد الآخر (دون أن يخسروا نقاطًا)، أو اتركهم يكشفونها بأنفسهم بنقاط.</span>
            {a.exercises.filter((e) => (e.evidence_total ?? 0) > 0).map((e) => (
              <div key={e.id} className="row" style={{ flexWrap: "wrap" }}>
                <span className="f"><b>{e.title}</b><br /><span className="mu" style={{ fontSize: 14 }}>مكشوف للصف: {e.released ?? 0} من {e.evidence_total}</span></span>
                <button type="button" className="btn sm" disabled={busy || (e.released ?? 0) >= (e.evidence_total ?? 0)} onClick={() => release(e.id, (e.released ?? 0) + 1)}>اكشف الدليل التالي</button>
                {(e.released ?? 0) > 0 && <button type="button" className="btn sm" disabled={busy} onClick={() => release(e.id, 0)}>أخفِها</button>}
              </div>
            ))}
          </section>
        )}
        <section className="card" aria-labelledby="ans-h">
          <h2 id="ans-h">الإجابات والتصحيح</h2>
          <span className="mu" style={{ fontSize: 14 }}>الحكم ودرجة الدليل يُصحَّحان آليًا. ضع درجة التعليل وما أضفته من معايير، واكتب ملاحظة. تصحيحك يتقدّم على الآلي.</span>
          {rows && !rows.answers.length && <span className="mu">لم يسلّم أحد بعد.</span>}
          {rows?.students.map((s) => {
            const list = byStudent.get(s.user_id) ?? [];
            return (
              <StudentBlock key={s.user_id} name={s.name} list={list} a={a}>
                {list.map((x) => <GradeForm key={x.id} a={a} x={x} title={titles.get(x.exercise_id)?.title ?? ""} answer={titles.get(x.exercise_id)?.answer} onDone={load} />)}
              </StudentBlock>
            );
          })}
        </section>
      </div>
      {edit && <AssignmentEditor cid={a.class_id} a={a} onDone={() => { setEdit(false); reload(); load(); }} onCancel={() => setEdit(false)} />}
    </div>
  );
}

/** كتلة طالب في قائمة التصحيح: تبقى مفتوحة بعد تصحيح آخر إجابة، فيُرى «حُفظ التصحيح». */
function StudentBlock({ name, list, a, children }: { name: string; list: TAns[]; a: AssignFull; children: React.ReactNode }) {
  const [open, setOpen] = useState(() => list.some((x) => !x.graded || x.needs_regrade));
  const done = list.filter((x) => x.graded && !x.needs_regrade).length;
  const regrade = list.filter((x) => x.needs_regrade).length;
  return (
    <details className="student-block" open={open} onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary><b>{name}</b> · {list.length ? `صُحّح ${done} من ${countAr(list.length, SUBMITTED)}` : "لم يسلّم"} (من {countAr(a.exercises.length, EXERCISES_GEN)})
        {regrade ? ` · يُعاد تصحيح ${regrade}` : ""}{list.some((x) => x.late) ? " · متأخر" : ""}</summary>
      {children}
    </details>
  );
}

const SUBMITTED = { one: "إجابة مُسلَّمة", two: "إجابتين مُسلَّمتين", few: "إجابات مُسلَّمة", many: "إجابة مُسلَّمة", zero: "لا إجابات" };

function GradeForm({ a, x, title, answer, onDone }: { a: AssignFull; x: TAns; title: string; answer?: ExView["answer"]; onDone: () => unknown }) {
  const [scores, setScores] = useState<Record<string, string>>(() => Object.fromEntries(a.rubric.map((c) => [c.key!, x.scores?.[c.key!] != null ? String(x.scores[c.key!]) : ""])));
  const [comment, setComment] = useState(x.comment ?? "");
  const [m, setM] = useState<{ k: "ok" | "err"; t: string } | null>(null);
  const [busy, guard] = useSubmit();
  const save = (e: React.FormEvent) => { e.preventDefault(); return guard(async () => {
    setM(null);
    const body = { scores: Object.fromEntries(Object.entries(scores).filter(([, v]) => v !== "").map(([k, v]) => [k, Number(v)])), comment };
    try { await api(`/api/classroom/answers/${x.id}/grade`, { method: "POST", body }); setM({ k: "ok", t: "حُفظ التصحيح." }); await onDone(); }
    catch (er) { setM({ k: "err", t: (er as Error).message }); }
  }); };
  const total = a.rubric.reduce((s, c) => s + (Number(scores[c.key!]) || 0), 0);
  return (
    <form className="grade-form" onSubmit={save} aria-label={`تصحيح إجابة ${x.student} عن ${title}`}>
      <div><b>{title}</b>{x.late && <span className="pill p-warn" style={{ marginInlineStart: 6 }}>متأخر</span>}{x.needs_regrade ? <span className="pill p-warn" style={{ marginInlineStart: 6 }}>يُعاد التصحيح: معيار جديد</span>
        : x.graded && <span className="pill p-ok" style={{ marginInlineStart: 6 }}>مصحّح</span>}</div>
      <div className="mu" style={{ fontSize: 14 }}>حكمه: <b>{x.response.label}</b> · درجة الدليل: <b>{x.response.grade}</b>{answer ? ` (الصحيح: ${answer.label} · ${answer.grade})` : ""}</div>
      <blockquote className="reasoning">{x.response.reasoning || "لم يكتب تعليلًا."}</blockquote>
      {x.response.steps && Object.keys(x.response.steps).length > 0 && <ul className="mu" style={{ fontSize: 14 }}>{Object.entries(x.response.steps).map(([k, v]) => <li key={k}>{k}: {v.finding}</li>)}</ul>}
      {!!x.response.hints && <span className="mu" style={{ fontSize: 14 }}>كشف {x.response.hints} من الأدلة بنفسه (خُصم 5٪ عن كل دليل من المجموع).</span>}
      {!!x.peer?.length && <details><summary>تقييم الزملاء ({x.peer.length})</summary><ul>{x.peer.map((p, i) => <li key={i}><b>{p.by}</b>: {Object.entries(p.scores).map(([k, v]) => `${a.rubric.find((c) => c.key === k)?.name ?? k} ${v}`).join("، ")}{p.comment ? ` — ${p.comment}` : ""}</li>)}</ul></details>}
      <div className="score-grid">
        {a.rubric.map((c) => (
          <label key={c.key} className="fld">{c.name} (من {c.max}){c.auto ? <span className="mu" style={{ fontWeight: 400, fontSize: 13 }}>آلي: {x.auto[c.key!] ?? 0}</span> : null}
            <input className="inp num" type="number" min={0} max={c.max} step="0.5" value={scores[c.key!]} onChange={(e) => setScores({ ...scores, [c.key!]: e.target.value })} />
          </label>
        ))}
      </div>
      <label className="fld">ملاحظة للطالب<textarea className="inp" rows={2} maxLength={3000} value={comment} onChange={(e) => setComment(e.target.value)} /></label>
      <div className="row" style={{ gap: 8 }}>
        <button className="btn pri sm" disabled={busy}>{busy ? "يُحفظ…" : `احفظ التصحيح (${total} من ${a.rubric_total})`}</button>
        <Msg m={m} />
      </div>
    </form>
  );
}

// ---------- تحدي الأسبوع ----------

type Ch = { is_teacher: boolean; week?: string; chosen?: boolean; open_scope?: boolean; labels?: string[]; grades?: string[];
  challenge: (ExView & { challenge_id: number }) | null;
  mine?: { score: number; response: { label: string; grade: string }; feedback: { label: string; grade: string; reasoning: string; missed: string[] } } | null;
  leaderboard?: { rank: number; name: string; score: number; me: boolean }[] };

function Challenge({ c, onDone }: { c: ClassFull; onDone: () => unknown }) {
  const l = useLoad(() => api<Ch>(`/api/classroom/classes/${c.id}/challenge`), [c.id]);
  const ex = useLoad(() => (c.is_teacher ? api<ExRow[]>("/api/classroom/exercises") : Promise.resolve([] as ExRow[])), [c.is_teacher]);
  const [f, setF] = useState({ label: "", grade: "", reasoning: "" });
  const [pick, setPick] = useState("");
  const [showName, setShowName] = useState(!!c.show_name);
  const [m, setM] = useState<{ k: "ok" | "err"; t: string } | null>(null);
  const [busy, guard] = useSubmit();
  const d = l.data;
  const run = (fn: () => Promise<unknown>, ok: string) => guard(async () => {
    setM(null);
    try { await fn(); await l.reload(); setM({ k: "ok", t: ok }); } catch (x) { setM({ k: "err", t: (x as Error).message }); }
  });
  if (!d) return <LoadState l={l} what="التحدي" />;
  const ch = d.challenge;
  return (
    <div className="cols">
      <section className="card grow" aria-labelledby="ch-h">
        <h2 id="ch-h">تحدي الأسبوع</h2>
        {!ch && <span className="mu">لا تمارين منشورة بعد في «حالات للتدريب».</span>}
        {ch && <>
          <span className="mu" style={{ fontSize: 14 }}>{d.chosen ? "اختاره المدرّس" : "اختير عشوائيًا من «حالات للتدريب»"} · محاولة واحدة لكل طالب، والترتيب داخل الصف فقط.</span>
          {c.is_teacher && d.open_scope && <div className="msg" role="note">هذا تمرين عام: يستطيع الطلاب فتحه في «التمارين» ورؤية حله قبل التحدي. اختر تمرينًا «للصفوف فقط» إن أمكن.</div>}
          <h3>{ch.title}</h3>
          {ch.instructions && <p>{ch.instructions}</p>}
          <MaterialPanel e={ch} hintUrl={c.is_teacher ? undefined : `/api/classroom/challenges/${ch.challenge_id}/hint`} onHint={() => l.reload()} done={!!d.mine} label="مادة التحدي" />
          {!c.is_teacher && !d.mine && (
            <form className="answer-form" onSubmit={(e) => { e.preventDefault(); run(() => api(`/api/classroom/challenges/${ch.challenge_id}/answer`, { method: "POST", body: f }), "سُلّمت إجابتك."); }}>
              <label className="fld">الحكم<select className="inp" value={f.label} onChange={(x) => setF({ ...f, label: x.target.value })}><option value="">اختر…</option>{d.labels?.map((x) => <option key={x}>{x}</option>)}</select></label>
              <label className="fld">درجة الدليل<select className="inp" value={f.grade} onChange={(x) => setF({ ...f, grade: x.target.value })}><option value="">اختر…</option>{d.grades?.map((x) => <option key={x}>{x}</option>)}</select></label>
              <label className="fld">التعليل<textarea className="inp" rows={3} maxLength={5000} value={f.reasoning} onChange={(x) => setF({ ...f, reasoning: x.target.value })} /></label>
              <button className="btn pri" disabled={busy || !f.label || !f.grade}>{busy ? "يُسلَّم…" : "سلّم"}</button>
            </form>
          )}
          {d.mine && (
            <div className="msg ok" aria-label="نتيجتك في التحدي">
              <b>نتيجتك: {Math.round(d.mine.score)} / 100</b>
              <ul><li>{d.mine.feedback.label}</li><li>{d.mine.feedback.grade}</li><li>{d.mine.feedback.reasoning}{d.mine.feedback.missed.length ? ` فاتك: ${d.mine.feedback.missed.join("، ")}` : ""}</li></ul>
            </div>
          )}
          {ch.answer && <details><summary>الحل النموذجي</summary><p><b>{ch.answer.label}</b> · {ch.answer.grade}</p><p>{ch.answer.explanation}</p></details>}
        </>}
        <Msg m={m} />
      </section>
      <div className="side" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <section className="card" aria-labelledby="lb-h">
          <h2 id="lb-h">ترتيب الصف</h2>
          {!d.leaderboard?.length && <span className="mu">لم يحل أحد بعد.</span>}
          <ol className="leaderboard">
            {d.leaderboard?.map((r) => <li key={r.rank} className={r.me ? "me" : ""}><span>{r.rank}. {r.name}{r.me ? " (أنت)" : ""}</span><b>{Math.round(r.score)}</b></li>)}
          </ol>
          {!c.is_teacher && (
            <label className="chk">
              <input type="checkbox" checked={showName} disabled={busy}
                onChange={(e) => { const v = e.target.checked; setShowName(v);
                  run(async () => { try { await api(`/api/classroom/classes/${c.id}/me`, { method: "PUT", body: { show_name: v } }); } catch (x) { setShowName(!v); throw x; } await onDone(); },
                    v ? "يظهر اسمك في ترتيب الصف." : "صرت «مشارك» في الترتيب."); }} />
              <span>أظهر اسمي في ترتيب الصف (وإلا أظهر «مشارك»)</span>
            </label>
          )}
        </section>
        {c.is_teacher && (
          <section className="card" aria-labelledby="pk-h">
            <h2 id="pk-h">اختر تحدي هذا الأسبوع</h2>
            <span className="mu" style={{ fontSize: 14 }}>يمكن تغييره ما دام لم يحله أحد.</span>
            <label className="fld">التمرين<select className="inp" value={pick} onChange={(e) => setPick(e.target.value)}>
              <option value="">اختر…</option>{(ex.data ?? []).filter((e) => e.published).sort((x, y) => (x.scope === "class" ? 0 : 1) - (y.scope === "class" ? 0 : 1))
                .map((e) => <option key={e.id} value={e.id}>{e.title}{e.scope === "open" ? " (عام: حله ظاهر في التمارين)" : " (للصفوف فقط)"}</option>)}
            </select></label>
            {(ex.data ?? []).find((e) => String(e.id) === pick)?.scope === "open" &&
              <span className="field-err" role="note">الطلاب يرون حل التمرين العام في «التمارين»، فالأفضل تمرين «للصفوف فقط».</span>}
            <button type="button" className="btn pri" disabled={busy || !pick}
              onClick={() => run(() => api(`/api/classroom/classes/${c.id}/challenge`, { method: "POST", body: { exercise_id: Number(pick) } }), "صار تحدي هذا الأسبوع.")}>اعتمد</button>
          </section>
        )}
      </div>
    </div>
  );
}

// ---------- درجاتي ----------

type MyG = { class_id: number; class_name: string;
  assignments: (Result & { id: number; title: string; due_at: string | null; comments: { exercise: string; n: number; text: string }[] })[] }[];

export function MyGrades() {
  const l = useLoad(() => api<MyG>("/api/classroom/my-grades"), []);
  return (
    <section className="card" aria-labelledby="mg-h">
      <h2 id="mg-h">درجاتي</h2>
      <span className="mu" style={{ fontSize: 14 }}>درجاتك وملاحظات مدرّسيك. لا يراها إلا أنت ومدرّس الصف.</span>
      <LoadState l={l} what="الدرجات" />
      {l.data && !l.data.length && <span className="mu">لم تنضم إلى صف بعد. <Link to="/training/classes">انضم برمز من مدرّسك</Link>.</span>}
      {l.data?.map((c) => (
        <div key={c.class_id}>
          <h3><Link to={`/training/classes/${c.class_id}`}>{c.class_name}</Link></h3>
          {!c.assignments.length && <span className="mu">لا واجبات بعد.</span>}
          {c.assignments.map((a) => (
            <div key={a.id} className="row">
              <span className="f"><Link to={`/training/assignments/${a.id}`}><b>{a.title}</b></Link>
                {a.comments.map((t, i) => <span key={i} className="mu" style={{ display: "block", fontSize: 14 }}>ملاحظة على التمرين {t.n} ({t.exercise}): {t.text}</span>)}</span>
              <span className={`pill ${resultPill(a)}`}>{resultText(a)}</span>
            </div>
          ))}
        </div>
      ))}
    </section>
  );
}
