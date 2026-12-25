// صفحات المهام بخطوات مصوّرة (بطاقات تتقلّب وحدها كعرض قصير، دون فيديو ولا خدمة خارجية)، ودليل التدريب المطبوع لكل دور.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { taskShot, type Task } from "./tasks";

const reduced = () => !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

/** بطاقات الخطوات: صورة كل خطوة مع نصها، تتقلّب كل 4 ثوانٍ بزر «شغّل» (لا تلقائيًا لمن طلب حركة أقل). */
export function StepCards({ task }: { task: Task }) {
  const shots = task.steps.map((s, i) => (s.shot ? taskShot(task.id, i + 1) : ""));
  const [ok, setOk] = useState<Record<number, boolean>>({});
  const [i, setI] = useState(0);
  const [play, setPlay] = useState(false);
  const have = shots.filter((x, k) => x && ok[k] !== false);
  useEffect(() => {
    if (!play) return;
    const t = setInterval(() => setI((x) => (x + 1) % task.steps.length), 4000);
    return () => clearInterval(t);
  }, [play, task.steps.length]);
  if (!shots.some(Boolean) || !have.length) return null;
  const src = shots[i];
  return (
    <div className="stepcard no-print-anim" data-stepcards={task.id}>
      <figure>
        {src && ok[i] !== false
          ? <img src={src} alt={`الخطوة ${i + 1}: ${task.steps[i].text}`} loading="lazy" onError={() => setOk((o) => ({ ...o, [i]: false }))} />
          : <div className="mu" style={{ padding: 24, textAlign: "center" }}>لا صورة لهذه الخطوة.</div>}
        <figcaption aria-live="polite">الخطوة {i + 1} من {task.steps.length}: {task.steps[i].text}</figcaption>
      </figure>
      <div className="dots" role="group" aria-label="الخطوات">
        {task.steps.map((_, k) => <button key={k} type="button" aria-current={k === i ? "step" : undefined} aria-label={`الخطوة ${k + 1}`} onClick={() => { setPlay(false); setI(k); }}>{k + 1}</button>)}
        <button type="button" aria-pressed={play} onClick={() => setPlay(!play)} style={{ paddingInline: 12 }} disabled={reduced() && !play}
          title={reduced() ? "طلبت حركة أقل في جهازك؛ تنقّل بالأرقام" : undefined}>{play ? "أوقف" : "شغّل"}</button>
      </div>
    </div>
  );
}

export function TaskView({ task }: { task: Task }) {
  return (
    <section className="card" id={`task-${task.id}`} aria-labelledby={`tk-${task.id}`} data-task={task.id}>
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <h2 id={`tk-${task.id}`} style={{ flex: 1 }}>{task.title}</h2>
        <span className="pill p-n">نحو {task.minutes} دقائق</span>
        {task.open && <Link className="btn sm pri no-print" to={task.open}>ابدأ الآن</Link>}
      </div>
      <ol className="task-steps">{task.steps.map((s, k) => <li key={k}>{s.text}</li>)}</ol>
      <p className="task-result"><b>النتيجة المتوقعة:</b> {task.result}</p>
      <StepCards task={task} />
    </section>
  );
}
