// صفحات المهام بخطوات مصوّرة (بطاقات تتقلّب وحدها كعرض قصير، دون فيديو ولا خدمة خارجية)، ودليل التدريب المطبوع لكل دور.
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { MdView, parseMd } from "../../lib/markdown";
import { manualFor } from "../../manual";
import { visiblePermissions } from "../../nav";
import { useSession } from "../../session";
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

type RoleRow = { key: string; name_ar: string; permissions: string[] };

/** «دليل التدريب»: النص الكامل خطوة بخطوة، لدورك أو لأي دور (للمدير)، يُطبع أو يُحفظ PDF. */
export function Manual() {
  const { me } = useSession();
  const [roles, setRoles] = useState<RoleRow[] | null>(null);
  const isAdmin = !!me && ["users.manage", "system.manage"].some((p) => me.access.effective.includes(p));
  const [who, setWho] = useState<string>("me");
  useEffect(() => {
    if (isAdmin) api<RoleRow[] | { roles: RoleRow[] }>("/api/admin/roles").then((r) => setRoles(Array.isArray(r) ? r : r.roles)).catch(() => setRoles(null));
  }, [isAdmin]);
  const perms = useMemo<Set<string> | null>(() => {
    if (!me) return new Set();
    if (who === "all") return null;
    if (who === "me") return visiblePermissions(me.access, me.preferences.view_as_role);
    const r = roles?.find((x) => x.key === who) ?? me.access.roles.find((x) => x.key === who);
    return new Set(r?.permissions ?? []);
  }, [me, who, roles]);
  const parts = useMemo(() => manualFor(perms).map((p) => ({ ...p, blocks: parseMd(p.md) })), [perms]);
  if (!me) return null;
  const choices: [string, string][] = [["me", "ما أستطيعه أنا"],
    ...((isAdmin && roles ? roles : me.access.roles.filter((r) => r.active)).map((r) => [r.key, `دور ${r.name_ar}`] as [string, string])),
    ...(isAdmin ? [["all", "الدليل كاملًا"] as [string, string]] : [])];
  const label = choices.find(([k]) => k === who)?.[1] ?? "";
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }} data-manual>
      <section className="card no-print">
        <h2>دليل التدريب</h2>
        <span className="mu">كل وظيفة خطوة بخطوة، بنص الأزرار كما تراه، مع «ما الذي تراه» وتمرين. يظهر لك ما يخص الدور المختار وحده. اطبعه أو احفظه PDF من زر الطباعة.</span>
        <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "flex-end" }}>
          <label className="fld" style={{ minWidth: 220 }}>الدليل لـ
            <select className="inp" value={who} onChange={(e) => setWho(e.target.value)}>{choices.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select></label>
          <button type="button" className="btn pri" onClick={() => window.print()}>اطبع الدليل / احفظه PDF</button>
          <Link className="btn" to="/help">الدليل المختصر والمهام</Link>
        </div>
        <nav aria-label="فهرس دليل التدريب"><ol className="manual-toc">{parts.map((p) => <li key={p.key}><a href={`#${p.id}`}>{p.title}</a></li>)}</ol></nav>
      </section>
      <article className="card manual" dir="rtl" lang="ar">
        <p className="mu" style={{ margin: 0 }}>دليل التدريب الكامل — {label}. الأوقات كلها بتوقيت عمّان.</p>
        {parts.map((p) => <section key={p.key} id={p.id}><MdView blocks={p.blocks} /></section>)}
      </article>
    </div>
  );
}
