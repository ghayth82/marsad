// الدروس التفاعلية: شرح قصير، مثال محلول، وتمرين بتصحيح فوري. والتقدّم محفوظ لكل طالب، وشهادة إتمام للطباعة.
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../../api";
import { countAr, W } from "../../lib/i18n";
import { LoadState, NotFound, useLoad, useSubmit } from "../../ui/LoadState";

type Row = { key: string; title: string; summary: string; minutes: number; solved: number; total: number; first_try: number; completed_at: string | null };
type Lesson = Row & { explain: string[]; steps: { title: string; text: string }[];
  example: { title: string; material: string; steps: string[]; result: string };
  practice: { q: string; choices: string[] }[]; solved_items: Record<string, { answer: number; why: string; revealed?: boolean }>; next: string | null; prev: string | null };
type Check = { correct: boolean; answer?: number; why?: string; hint?: string; revealed?: boolean; completed: boolean; solved: number; total: number; tries: number };

const LESSON_FORMS = { one: "درس", two: "درسين", few: "دروس", many: "درسًا", zero: "لا دروس" };

export function Lessons() {
  const l = useLoad(() => api<Row[]>("/api/classroom/lessons"), []);
  const rows = l.data ?? [];
  const done = rows.filter((r) => r.completed_at).length;
  return (
    <div className="cols">
      <section className="card grow" aria-labelledby="ls-h">
        <h2 id="ls-h">دروس التحقق</h2>
        <span className="mu">كل درس: شرح قصير، ثم مثال محلول خطوة بخطوة، ثم أسئلة تعرف جوابها فورًا. تقدّمك محفوظ.</span>
        <LoadState l={l} what="الدروس" />
        <ol className="lesson-list">
          {rows.map((r, i) => (
            <li key={r.key}>
              <Link to={`/training/lessons/${r.key}`} className="lesson-link">
                <span className="lesson-n" aria-hidden>{i + 1}</span>
                <span className="f"><b>{r.title}</b><br /><span className="mu" style={{ fontSize: 14 }}>{r.summary}</span></span>
                {r.completed_at ? <span className="pill p-ok">مكتمل · {r.first_try} من {r.total} من أول محاولة</span>
                  : r.solved ? <span className="pill p-warn">{r.solved} من {r.total}</span>
                  : <span className="pill p-n">{r.minutes} دقائق</span>}
              </Link>
            </li>
          ))}
        </ol>
      </section>
      {l.data && (
        <section className="card side" aria-labelledby="cert-h">
          <h2 id="cert-h">تقدّمك</h2>
          <p><b>أتممت {done} من {countAr(rows.length, LESSON_FORMS)}</b></p>
          <div className="meter" role="progressbar" aria-valuemin={0} aria-valuemax={rows.length} aria-valuenow={done} aria-label="نسبة الإتمام">
            <span style={{ width: `${rows.length ? (100 * done) / rows.length : 0}%` }} />
          </div>
          {done > 0 && done === rows.length && <a className="btn pri" href="/api/classroom/certificate?auto=1" target="_blank" rel="noopener">شهادة الإتمام (اطبعها أو احفظها PDF)</a>}
          {done > 0 && done < rows.length && <>
            <span className="mu" style={{ fontSize: 14 }}>شهادة الإتمام بعد الدروس كلها. حتى ذلك يمكنك طباعة «شهادة مشاركة» بما أكملته.</span>
            <a className="btn" href="/api/classroom/certificate?auto=1" target="_blank" rel="noopener">شهادة مشاركة (اطبعها أو احفظها PDF)</a>
          </>}
          {done === 0 && <span className="mu">أكمل درسًا لتظهر «شهادة مشاركة» باسمك، و«شهادة الإتمام» بعد الدروس كلها.</span>}
          <span className="mu" style={{ fontSize: 13 }}>تُكتب الشهادة باسمك الكامل كما في <Link to="/preferences#name">تفضيلاتي</Link>.</span>
        </section>
      )}
    </div>
  );
}

export function LessonPage() {
  const { key = "" } = useParams();
  const l = useLoad(() => api<Lesson>(`/api/classroom/lessons/${encodeURIComponent(key)}`), [key], { notFound: true });
  if (l.notFound) return <NotFound what="الدرس" back="/training/lessons" backLabel="كل الدروس" />;
  const d = l.data;
  if (!d) return <LoadState l={l} what="الدرس" />;
  return (
    <article className="cols lesson">
      <div className="grow" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <section className="card" aria-labelledby="lp-h">
          <span className="mu"><Link to="/training/lessons">الدروس</Link> › {d.title} · نحو {countAr(d.minutes, W.minute)}</span>
          <h2 id="lp-h">{d.title}</h2>
          {d.explain.map((p, i) => <p key={i}>{p}</p>)}
          <ol className="lesson-steps">{d.steps.map((s) => <li key={s.title}><b>{s.title}:</b> {s.text}</li>)}</ol>
        </section>
        <section className="card" aria-labelledby="ex-h">
          <h2 id="ex-h">مثال محلول: {d.example.title}</h2>
          <div className="card material" aria-label="المادة">{d.example.material}</div>
          <ol>{d.example.steps.map((s, i) => <li key={i}>{s}</li>)}</ol>
          <div className="msg ok">{d.example.result}</div>
        </section>
        <Practice key={key} d={d} onChange={l.reload} />
        <nav className="row" aria-label="التنقل بين الدروس" style={{ justifyContent: "space-between" }}>
          {d.prev ? <Link className="btn" to={`/training/lessons/${d.prev}`}>الدرس السابق</Link> : <span />}
          {d.next ? <Link className="btn pri" to={`/training/lessons/${d.next}`}>الدرس التالي</Link> : <Link className="btn" to="/training/lessons">كل الدروس</Link>}
        </nav>
      </div>
    </article>
  );
}

function Practice({ d, onChange }: { d: Lesson; onChange: () => unknown }) {
  const [res, setRes] = useState<Record<number, Check & { choice: number; wrong: number[] }>>({});
  const [busy, guard] = useSubmit();
  const [err, setErr] = useState("");
  const [completed, setCompleted] = useState(!!d.completed_at);
  const pick = (qi: number, choice: number) => guard(async () => {
    setErr("");
    try {
      const r = await api<Check>(`/api/classroom/lessons/${d.key}/check`, { method: "POST", body: { question: qi, choice } });
      setRes((x) => ({ ...x, [qi]: { ...r, choice, wrong: r.correct ? x[qi]?.wrong ?? [] : [...(x[qi]?.wrong ?? []), choice] } }));
      if (r.completed && !completed) { setCompleted(true); onChange(); }
    } catch (x) { setErr((x as Error).message); }
  });
  return (
    <section className="card" aria-labelledby="pr-h">
      <h2 id="pr-h">تمرّن</h2>
      <span className="mu">اختر جوابًا. إن أخطأت فجرّب مرة ثانية؛ يظهر الجواب الصحيح وتعليله بعد الإصابة أو بعد محاولتين. درجتك ما أصبته من أول محاولة.</span>
      {d.practice.map((q, qi) => {
        const r = res[qi];
        const before = d.solved_items[String(qi)];
        const shown = r?.answer ?? before?.answer;
        const closed = r ? r.answer !== undefined : !!before;
        return (
          <fieldset key={qi} className="quiz" disabled={busy}>
            <legend><b>{qi + 1}. {q.q}</b></legend>
            {q.choices.map((c, ci) => {
              const mark = closed && ci === shown ? "ok" : r?.wrong.includes(ci) ? "bad" : "";
              return (
                <button key={ci} type="button" className={`choice ${mark}`} aria-pressed={r?.choice === ci} disabled={closed || r?.wrong.includes(ci)}
                  onClick={() => pick(qi, ci)}>
                  {c}{mark === "ok" ? " ✓" : mark === "bad" ? " ✗" : ""}
                </button>
              );
            })}
            {r && r.answer === undefined && <div className="msg err" role="status">{r.hint}</div>}
            {r && r.answer !== undefined && <div className={`msg ${r.correct ? "ok" : "err"}`} role="status">{r.correct ? "أصبت. " : "الجواب الصحيح هو المُعلَّم بـ ✓. "}{r.why}</div>}
            {!r && before && <div className="msg ok">{before.revealed ? "ظهر جوابه بعد محاولتين." : "أصبته من قبل."} {before.why}</div>}
          </fieldset>
        );
      })}
      {err && <div className="msg err" role="alert">{err}</div>}
      {completed && <div className="msg ok" role="status">أكملت هذا الدرس. <Link to="/training/lessons">ارجع إلى الدروس</Link> لترى تقدّمك وشهادتك.</div>}
    </section>
  );
}
