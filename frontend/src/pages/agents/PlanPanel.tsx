// «خطة تحقق» على بطاقة الشائعة: المساعد يقترح خطوات مرتبة (يقرأ فقط)، كل خطوة أداة حقيقية في البرنامج.
// «نفّذ هذه الخطوة» يمر بقواعد «اسمح / اسأل / امنع»، والنتيجة دليل مقترح لا يُضاف إلا بـ«اقبله دليلًا».
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { countAr, fmtDateTimeAr } from "../../lib/i18n";
import { LoadState, useLoad, useSubmit } from "../../ui/LoadState";

export type Step = {
  n: number; tool: string; tool_name: string; kind: "auto" | "manual" | "agent"; title: string; why: string; params: Record<string, string>;
  status: string; status_ar: string; edited?: boolean; evidence_id?: number; batch_id?: number | null;
  result?: { summary: string; open?: string; details?: { links?: { name: string; url: string }[]; engines?: { name: string; url: string; howto: string }[] } };
  suggestion?: { kind: string; title: string; note: string; url: string } | null;
  helper?: { status: string; ok: boolean; error: string; engine: string; findings: string; to_check: string[]; suggested: string } | null;
};
export type Proposal = { run_id: number; engine: string; status: string; error: string; steps: Step[]; dropped: string[]; basic?: boolean };
export type Plan = {
  id: number; agent: string; status: "proposing" | "active" | "closed"; source: string; max_steps: number; created_at: string;
  created_by: string; chosen_at: string | null; steps: Step[]; batch_id: number | null;
  batch_status?: string; proposals?: Proposal[]; differ?: boolean; differ_text?: string;
};
type Tool = { key: string; name: string; kind: string; desc: string; params: Record<string, string> };
type Payload = { plans: Plan[]; agents: { id: number; name: string; description: string }[]; settings: { max_steps: number };
  can_assistant: boolean; can_work: boolean };

const PILL: Record<string, string> = { proposed: "p-n", done: "p-ok", running: "p-warn", skipped: "p-n", failed: "p-bad", blocked: "p-bad", accepted: "p-ok" };
const STEP = { one: "خطوة", two: "خطوتان", few: "خطوات", many: "خطوة", fem: true };

export function PlanPanel({ cid, onEvidence }: { cid: number; onEvidence?: () => void }) {
  const l = useLoad(() => api<Payload>(`/api/claims/${cid}/plans`), [cid]);
  const tools = useLoad(() => api<{ tools: Tool[] }>("/api/agents").then((d) => d.tools), []);
  const [agent, setAgent] = useState<string>("");
  const [msg, setMsg] = useState<{ k: "ok" | "err"; t: string } | null>(null);
  const [busy, submit] = useSubmit();
  const d = l.data;
  const cur = d?.plans.find((p) => p.status !== "closed");
  const waiting = !!cur && ((cur.status === "proposing" && cur.batch_status !== "done") || cur.steps.some((s) => s.status === "running" && s.helper?.status !== "done"));
  useEffect(() => {
    if (!waiting) return;
    const t = setInterval(() => l.reload(), 2000);
    return () => clearInterval(t);
  }, [waiting, l.reload]);  // eslint-disable-line react-hooks/exhaustive-deps
  const act = (fn: () => Promise<unknown>, ok: string, evidence = false) => submit(async () => {
    setMsg(null);
    try { await fn(); setMsg({ k: "ok", t: ok }); await l.reload(); if (evidence) onEvidence?.(); }
    catch (x) { setMsg({ k: "err", t: (x as Error).message }); await l.reload(); }
  });
  const propose = (basic: boolean) => act(() => api(`/api/claims/${cid}/plans`, { method: "POST", body: { basic, agent_id: agent ? Number(agent) : null } }),
    basic ? "جهزت «الخطة الأساسية»." : "طُلبت الخطة من المساعد. ستظهر الاقتراحات هنا.");
  return (
    <section className="card" aria-labelledby="plan-h" data-plan-panel>
      <h2 id="plan-h">خطة تحقق</h2>
      <span className="mu" style={{ fontSize: 13 }}>
        يقترح المساعد خطوات مرتبة، كل خطوة أداة في البرنامج. التخطيط قراءة فقط: لا يُنفَّذ شيء ولا يُضاف دليل إلا بضغطتك، ولا يُنشر شيء.
      </span>
      <LoadState l={l} what="خطط التحقق" />
      {d && d.can_work && !cur && (
        <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "flex-end" }}>
          {d.agents.length > 0 && d.can_assistant && (
            <label className="fld" style={{ minWidth: 200 }}>الوكيل
              <select className="inp" value={agent} onChange={(e) => setAgent(e.target.value)} aria-label="وكيل التحقق">
                <option value="">المساعد العام</option>
                {d.agents.map((a) => <option key={a.id} value={a.id} title={a.description}>{a.name}</option>)}
              </select>
            </label>)}
          {d.can_assistant && <button type="button" className="btn pri" disabled={busy} onClick={() => propose(false)} data-plan-propose>اقترح خطة تحقق</button>}
          <button type="button" className="btn" disabled={busy} onClick={() => propose(true)} data-plan-basic>خطة أساسية دون مساعد</button>
        </div>)}
      {msg && <div className={`msg ${msg.k}`} role={msg.k === "err" ? "alert" : "status"}>{msg.t}</div>}
      {cur && <PlanView cid={cid} p={cur} tools={tools.data ?? []} busy={busy} act={act} canWork={!!d?.can_work} />}
      {d && d.plans.filter((p) => p !== cur).length > 0 && (
        <details>
          <summary className="mu">خطط سابقة ({d.plans.filter((p) => p !== cur).length})</summary>
          {d.plans.filter((p) => p !== cur).map((p) => (
            <div key={p.id} className="row" style={{ flexDirection: "column", alignItems: "stretch" }}>
              <span className="mu" style={{ fontSize: 13 }}>#{p.id} · {p.source || "—"}{p.agent && ` · ${p.agent}`} · {fmtDateTimeAr(p.chosen_at || p.created_at)}</span>
              <ol style={{ margin: 0, paddingInlineStart: 20, fontSize: 13 }}>{p.steps.map((s) => <li key={s.n}>{s.title} — <span className="mu">{s.status_ar}</span></li>)}</ol>
            </div>))}
        </details>)}
    </section>
  );
}

type Act = (fn: () => Promise<unknown>, ok: string, evidence?: boolean) => Promise<unknown>;

function PlanView({ cid, p, tools, busy, act, canWork }: { cid: number; p: Plan; tools: Tool[]; busy: boolean; act: Act; canWork: boolean }) {
  const base = `/api/claims/${cid}/plans/${p.id}`;
  if (p.status === "proposing") {
    const ready = p.batch_status === "done";
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: 8 }} data-plan-proposals>
        {!ready && <div className="msg" role="status">يقترح المساعد الخطة الآن…{p.agent && ` (${p.agent})`}</div>}
        {p.differ && <div className="msg warn" data-plan-differ>{p.differ_text}</div>}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: 10 }}>
          {(p.proposals ?? []).map((x) => (
            <div key={x.run_id} className="card" style={{ margin: 0 }} data-plan-proposal={x.basic ? "basic" : x.engine}>
              <b>{x.engine}</b>
              {x.status !== "ok" && <span className="mu">{x.error || "لم يكتمل بعد"}</span>}
              {x.status === "ok" && !x.steps.length && <span className="mu">لم يقترح خطوات صالحة.</span>}
              <ol style={{ margin: "4px 0", paddingInlineStart: 20, fontSize: 14 }}>
                {x.steps.map((s) => <li key={s.n}><b>{s.title}</b>{s.why && <span className="mu"> — {s.why}</span>}<br /><span className="mu" style={{ fontSize: 12 }}>{tools.find((t) => t.key === s.tool)?.name ?? s.tool}</span></li>)}
              </ol>
              {x.dropped.length > 0 && <span className="mu" style={{ fontSize: 12 }}>لم يُقبل منها: {x.dropped.join("، ")} (أداة غير متاحة أو خطوات زائدة)</span>}
              {canWork && x.status === "ok" && x.steps.length > 0 && (x.basic || ready) &&
                <button type="button" className="btn sm pri" style={{ alignSelf: "flex-start" }} disabled={busy}
                        onClick={() => act(() => api(`${base}/choose`, { method: "POST", body: { run_id: x.run_id } }), "اعتُمدت الخطة. نفّذ خطواتها واحدة واحدة.")}>اعتمد هذه الخطة</button>}
            </div>))}
        </div>
      </div>);
  }
  const left = p.steps.filter((s) => s.status === "proposed").length;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8 }} data-plan-active>
      <span className="mu" style={{ fontSize: 13 }}>
        {p.source}{p.agent && ` · ${p.agent}`} · {countAr(p.steps.length, STEP)} (الحد {p.max_steps}) · {left ? `${countAr(left, STEP)} لم تُنفَّذ` : "نُظرت كل الخطوات"}
      </span>
      <ol style={{ margin: 0, paddingInlineStart: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: 8 }}>
        {p.steps.map((s) => <StepRow key={s.n} base={base} s={s} tools={tools} busy={busy} act={act} canWork={canWork} />)}
      </ol>
      {canWork && <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} disabled={busy}
                          onClick={() => act(() => api(`${base}/close`, { method: "POST" }), "أُغلقت الخطة، وتبقى في سجل الشائعة.")}>أغلق الخطة</button>}
    </div>);
}

function StepRow({ base, s, tools, busy, act, canWork }: { base: string; s: Step; tools: Tool[]; busy: boolean; act: Act; canWork: boolean }) {
  const [edit, setEdit] = useState(false);
  const [f, setF] = useState({ tool: s.tool, title: s.title, why: s.why, params: { ...s.params } });
  const tool = tools.find((t) => t.key === f.tool);
  const done = s.status === "accepted" || s.status === "skipped";
  const sug = s.suggestion || (s.helper?.ok ? { title: "رأي الوكيل المساعد", note: s.helper.findings } : null);
  return (
    <li className="row" style={{ flexDirection: "column", alignItems: "stretch", gap: 4, borderInlineStart: "3px solid var(--line, #ccc)", paddingInlineStart: 10 }} data-plan-step={s.n}>
      <span><b>{s.n}. {s.title}</b> <span className={`pill ${PILL[s.status] ?? "p-n"}`} data-step-status={s.status}>{s.status_ar}</span>{s.edited && <span className="mu" style={{ fontSize: 12 }}> (عدّلتها)</span>}</span>
      <span className="mu" style={{ fontSize: 13 }}>{[s.tool_name !== s.title ? s.tool_name : "", s.why].filter(Boolean).join(" — ")}</span>
      {s.result?.summary && <span style={{ fontSize: 14 }} data-step-result>{s.result.summary}</span>}
      {s.result?.open && <Link to={s.result.open} target="_blank" className="btn sm" style={{ alignSelf: "flex-start" }}>افتح الأداة</Link>}
      {(s.result?.details?.links ?? []).length > 0 && <span style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        {s.result!.details!.links!.map((x) => <a key={x.url} href={x.url} target="_blank" rel="noreferrer noopener" className="btn sm">{x.name}</a>)}</span>}
      {s.helper && !s.helper.ok && s.helper.status === "done" && <span className="msg err">{s.helper.error || "لم يرد الوكيل المساعد."}</span>}
      {s.helper?.ok && <span style={{ fontSize: 14 }}>رأي الوكيل ({s.helper.engine}): {s.helper.findings}{s.helper.to_check.length > 0 && <><br /><span className="mu">يحتاج تأكدًا: {s.helper.to_check.join("؛ ")}</span></>}</span>}
      {sug && s.status !== "accepted" && <span className="mu" style={{ fontSize: 13 }} data-step-suggestion>دليل مقترح: {sug.title}</span>}
      {s.status === "accepted" && <span className="mu" style={{ fontSize: 13 }}>أُضيف دليلًا (دون درجة: الدرجة لك).</span>}
      {canWork && !done && !edit && (
        <span style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          {s.status !== "running" && <button type="button" className="btn sm pri" disabled={busy} onClick={() => act(() => api(`${base}/steps/${s.n}/run`, { method: "POST" }), "نُفّذت الخطوة.")} data-step-run>نفّذ هذه الخطوة</button>}
          {sug && <button type="button" className="btn sm" disabled={busy} onClick={() => act(() => api(`${base}/steps/${s.n}/accept`, { method: "POST", body: {} }), "أُضيف الدليل إلى الشائعة.", true)} data-step-accept>اقبله دليلًا</button>}
          <button type="button" className="btn sm" disabled={busy} onClick={() => act(() => api(`${base}/steps/${s.n}/skip`, { method: "POST" }), "تُخطّيت الخطوة.")} data-step-skip>تخطَّها</button>
          <button type="button" className="btn sm" disabled={busy} onClick={() => setEdit(true)} data-step-edit>عدّلها</button>
        </span>)}
      {edit && (
        <form style={{ display: "flex", flexDirection: "column", gap: 6 }} aria-label={`تعديل الخطوة ${s.n}`}
              onSubmit={(e) => { e.preventDefault(); act(() => api(`${base}/steps/${s.n}`, { method: "PUT", body: f }), "عُدّلت الخطوة.").then(() => setEdit(false)); }}>
          <label className="fld">الأداة
            <select className="inp" value={f.tool} onChange={(e) => setF({ ...f, tool: e.target.value, params: {} })}>
              {tools.map((t) => <option key={t.key} value={t.key}>{t.name}</option>)}
            </select></label>
          {tool && <span className="mu" style={{ fontSize: 12 }}>{tool.desc}</span>}
          <label className="fld">الخطوة<input className="inp" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></label>
          <label className="fld">لماذا<input className="inp" value={f.why} onChange={(e) => setF({ ...f, why: e.target.value })} /></label>
          {tool && Object.entries(tool.params).map(([k, label]) => (
            <label key={k} className="fld">{label}
              <input className="inp" dir="auto" value={f.params[k] ?? ""} onChange={(e) => setF({ ...f, params: { ...f.params, [k]: e.target.value } })} data-param={k} /></label>))}
          <span style={{ display: "flex", gap: 6 }}>
            <button className="btn sm pri" disabled={busy}>احفظ الخطوة</button>
            <button type="button" className="btn sm" onClick={() => setEdit(false)}>إلغاء</button>
          </span>
        </form>)}
    </li>);
}
