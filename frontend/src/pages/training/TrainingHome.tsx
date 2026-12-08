// رئيسية المتدرّب والمدرّس: صفوفه، والواجبات المستحقة، والدروس، وتحدي الأسبوع؛ دون بطاقات العمل الصحفي ولا صندوق اللصق.
import { Link } from "react-router-dom";
import { api } from "../../api";
import { countAr, fmtDateTimeAr } from "../../lib/i18n";
import { LoadState, useLoad } from "../../ui/LoadState";

type Overview = {
  lessons_done: number; lessons_total: number; drafts: number; can_teach: boolean;
  open_assignments: { id: number; title: string; class_name: string; due_at: string | null }[];
  classes: { id: number; name: string; students?: number; teaching: boolean }[];
  to_grade: { id: number; title: string; class_name: string; count: number }[];
  challenges: { class_id: number; class_name: string; done: boolean }[];
};

const LESSONS = { one: "درس", two: "درسين", few: "دروس", many: "درسًا", zero: "لا دروس" };
const STUDENTS = { one: "طالب", two: "طالبان", few: "طلاب", many: "طالبًا", zero: "لا طلاب" };
const ANSWERS = { one: "إجابة تنتظر", two: "إجابتان تنتظران", few: "إجابات تنتظر", many: "إجابة تنتظر", zero: "" };
const DRAFTS = { one: "حالة منسوخة تنتظر", two: "حالتان منسوختان تنتظران", few: "حالات منسوخة تنتظر", many: "حالة منسوخة تنتظر", zero: "" };

export function TrainingHome({ name }: { name: string }) {
  const l = useLoad(() => api<Overview>("/api/classroom/overview"), []);
  const d = l.data;
  const teaching = d?.classes.filter((c) => c.teaching) ?? [];
  const enrolled = d?.classes.filter((c) => !c.teaching) ?? [];
  const pct = d && d.lessons_total ? Math.round((100 * d.lessons_done) / d.lessons_total) : 0;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }} data-home="training">
      <section className="card">
        <h2>أهلًا{name ? ` ${name}` : ""}</h2>
        <span className="mu">{d?.can_teach ? "صفوفك وما ينتظر تصحيحك ومراجعتك." : "صفوفك وواجباتك ودروسك وتحدي الأسبوع."}</span>
        <LoadState l={l} what="ملخص التدريب" />
      </section>
      {d && (
        <div className="g4">
          {d.can_teach && (
            <section className="card" data-card="to_grade">
              <h2>ينتظر تصحيحك</h2>
              {!d.to_grade.length && !d.drafts && <span className="mu">لا شيء ينتظر تصحيحك الآن.</span>}
              {d.to_grade.map((a) => (
                <div key={a.id} className="row"><Link className="f" to={`/training/assignments/${a.id}`}><b>{a.title}</b><br />
                  <span className="mu" style={{ fontSize: 14 }}>{a.class_name}</span></Link><span className="pill p-warn">{countAr(a.count, ANSWERS)}</span></div>
              ))}
              {d.drafts > 0 && <div className="row"><span className="f">{countAr(d.drafts, DRAFTS)} مراجعتك قبل النشر</span><Link className="btn sm" to="/training/sandbox">راجع</Link></div>}
            </section>
          )}
          {!d.can_teach && (
            <section className="card" data-card="due">
              <h2>واجبات مفتوحة</h2>
              {!d.open_assignments.length && <span className="mu">لا واجبات مفتوحة الآن. سيصلك تنبيه حين ينشر مدرّسك واجبًا.</span>}
              {d.open_assignments.map((a) => (
                <div key={a.id} className="row"><Link className="f" to={`/training/assignments/${a.id}`}><b>{a.title}</b><br />
                  <span className="mu" style={{ fontSize: 14 }}>{a.class_name}{a.due_at ? ` · التسليم ${fmtDateTimeAr(a.due_at)}` : " · دون موعد"}</span></Link></div>
              ))}
            </section>
          )}
          <section className="card" data-card="classes">
            <h2>صفوفي</h2>
            {!d.classes.length && (d.can_teach
              ? <span className="mu">لا صفوف بعد. <Link to="/training/classes">أنشئ أول صف</Link> وأعطِ طلابك رمز الانضمام.</span>
              : <span className="mu">لم تنضم إلى صف بعد. <Link to="/training/classes">اكتب رمز الانضمام</Link> الذي أعطاك إياه مدرّسك.</span>)}
            {teaching.map((c) => <div key={c.id} className="row"><Link className="f" to={`/training/classes/${c.id}`}>{c.name}</Link><span className="pill p-n">{countAr(c.students ?? 0, STUDENTS)}</span></div>)}
            {enrolled.map((c) => <div key={c.id} className="row"><Link className="f" to={`/training/classes/${c.id}`}>{c.name}</Link></div>)}
          </section>
          {!d.can_teach && (
            <section className="card" data-card="lessons">
              <h2>دروس التحقق</h2>
              <b>أكملت {d.lessons_done} من {countAr(d.lessons_total, LESSONS)}</b>
              <div className="meter" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} aria-label="نسبة إكمال الدروس"><span style={{ width: `${pct}%` }} /></div>
              <Link className="btn sm" style={{ alignSelf: "flex-start" }} to="/training/lessons">{d.lessons_done ? "تابع الدروس" : "ابدأ أول درس"}</Link>
            </section>
          )}
          {!!d.challenges.length && (
            <section className="card" data-card="challenge">
              <h2>تحدي الأسبوع</h2>
              {d.challenges.map((c) => (
                <div key={c.class_id} className="row"><Link className="f" to={`/training/classes/${c.class_id}#challenge`}>{c.class_name}</Link>
                  <span className={`pill ${c.done ? "p-ok" : "p-warn"}`}>{c.done ? "حللته" : "لم تحله بعد"}</span></div>
              ))}
            </section>
          )}
        </div>
      )}
    </div>
  );
}
