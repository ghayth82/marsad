// «خطة تحقق» على بطاقة الشائعة: المساعد يقترح خطوات مرتبة (يقرأ فقط)، كل خطوة أداة حقيقية في البرنامج.
// «نفّذ هذه الخطوة» يمر بقواعد «اسمح / اسأل / امنع»، والنتيجة دليل مقترح لا يُضاف إلا بـ«اقبله دليلًا».
import { useFeatures } from "../../lib/features";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { countAr, fmtDateTimeAr } from "../../lib/i18n";
import { LoadState, useLoad, useSubmit } from "../../ui/LoadState";
import { DateField } from "../../ui/DateField";

export type Step = {
  n: number; tool: string; tool_name: string; kind: "auto" | "manual" | "agent"; title: string; why: string; params: Record<string, string>;
  status: string; status_ar: string; edited?: boolean; ai_url?: boolean; evidence_id?: number; batch_id?: number | null;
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
/** نوع كل معامل في «عدّلها»: اختيار بأسماء عربية، أو تقويم، أو مدينة، أو ملف من أدلة الشائعة (r6 #6). */
export type Field = { type: "text" | "url" | "choice" | "date" | "place" | "media" | "number"; choices?: [string, string, string][]; default?: string; advanced?: boolean };
type Tool = { key: string; name: string; kind: string; desc: string; params: Record<string, string>; fields?: Record<string, Field> };
type City = { name: string; lat: number; lon: number };
type MediaRef = { id: number; title: string; kind: string };
type Payload = { plans: Plan[]; agents: { id: number; name: string; description: string }[]; settings: { max_steps: number };
  can_assistant: boolean; can_work: boolean; assistant?: { ready: boolean; reason: string }; media?: MediaRef[]; cities?: City[] };

const PILL: Record<string, string> = { proposed: "p-n", done: "p-ok", running: "p-warn", skipped: "p-n", failed: "p-bad", blocked: "p-bad", accepted: "p-ok" };
const STEP = { one: "خطوة", two: "خطوتان", few: "خطوات", many: "خطوة", fem: true };

/** «الإدارة ← المزايا»: «وكلاء التحقق وخطة التحقق» مطفأة = لا لوحة خطة على البطاقة (الخادم يرفضها أيضًا). */
export function PlanPanel(props: { cid: number; onEvidence?: () => void }) {
  const { on } = useFeatures();
  return on("agents") ? <PlanPanelInner {...props} /> : null;
}

function PlanPanelInner({ cid, onEvidence }: { cid: number; onEvidence?: () => void }) {
  const l = useLoad(() => api<Payload>(`/api/claims/${cid}/plans`), [cid]);
  const tools = useLoad(() => api<{ tools: Tool[] }>("/api/agents").then((d) => d.tools), []);
  const [agent, setAgent] = useState<string>("");
  const [msg, setMsg] = useState<{ k: "ok" | "err"; t: string } | null>(null);
  const [busy, submit] = useSubmit();
  const d = l.data;
  const aiReady = !!d?.can_assistant && d.assistant?.ready !== false;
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
          {/* المساعد غير جاهز: «الخطة الأساسية» هي الزر الرئيسي، وزر المساعد معطّل بسببه (r2 P2-13، r1 #8) */}
          {aiReady ? <>
            <button type="button" className="btn pri" disabled={busy} onClick={() => propose(false)} data-plan-propose>اقترح خطة تحقق</button>
            <button type="button" className="btn" disabled={busy} onClick={() => propose(true)} data-plan-basic>خطة أساسية دون مساعد</button>
          </> : <>
            <button type="button" className="btn pri" disabled={busy} onClick={() => propose(true)} data-plan-basic>خطة أساسية دون مساعد</button>
            {d.can_assistant && <button type="button" className="btn" disabled title={d.assistant?.reason} data-plan-propose>اقترح بالمساعد</button>}
          </>}
        </div>)}
      {d && d.can_work && !cur && !aiReady && d.can_assistant && d.assistant?.reason &&
        <span className="mu" style={{ fontSize: 13 }} data-plan-ai-reason>{d.assistant.reason}</span>}
      {msg && <div className={`msg ${msg.k}`} role={msg.k === "err" ? "alert" : "status"}>{msg.t}</div>}
      {cur && <PlanView cid={cid} p={cur} tools={tools.data ?? []} busy={busy} act={act} canWork={!!d?.can_work} ctx={{ media: d?.media ?? [], cities: d?.cities ?? [] }} />}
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

type Ctx = { media: MediaRef[]; cities: City[] };

function PlanView({ cid, p, tools, busy, act, canWork, ctx }: { cid: number; p: Plan; tools: Tool[]; busy: boolean; act: Act; canWork: boolean; ctx: Ctx }) {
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
  const nextN = p.steps.find((s) => s.status === "proposed")?.n;  // الخطوة التالية وحدها زرها رئيسي
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8 }} data-plan-active>
      <span className="mu" style={{ fontSize: 13 }}>
        {p.source}{p.agent && ` · ${p.agent}`} · {countAr(p.steps.length, STEP)} · {left ? `${countAr(left, STEP)} لم تُنفَّذ` : "نُظرت كل الخطوات"}
      </span>
      <ol style={{ margin: 0, paddingInlineStart: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: 8 }}>
        {p.steps.map((s) => <StepRow key={s.n} base={base} s={s} tools={tools} busy={busy} act={act} canWork={canWork} next={s.n === nextN} ctx={ctx} />)}
      </ol>
      {canWork && <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} disabled={busy}
                          onClick={() => act(() => api(`${base}/close`, { method: "POST" }), "أُغلقت الخطة، وتبقى في سجل الشائعة.")}>أغلق الخطة</button>}
    </div>);
}

// كل معاملات الخطوة ظاهرة على سطرها قبل «نفّذ» (r3 #5): الرابط كاملًا وطريقة فتحه، لا العنوان الذي كتبه المساعد وحده.
const MODE_AR: Record<string, string> = { direct: "افتحه من البرنامج", archive: "عبر الأرشيف", offline: "دون فتح" };
function StepParams({ s, tools }: { s: Step; tools: Tool[] }) {
  const labels = tools.find((t) => t.key === s.tool)?.params ?? {};
  const rows = Object.entries(s.params ?? {}).filter(([, v]) => v !== "" && v != null);
  if (!rows.length) return null;
  return (
    <span className="mu" style={{ fontSize: 12, display: "flex", flexDirection: "column", gap: 2 }} data-step-params>
      {rows.map(([k, v]) => (
        <span key={k}>{labels[k] ?? k}:{" "}
          {k === "url" || k === "image_url"
            ? <code dir="ltr" style={{ overflowWrap: "anywhere" }} data-step-url>{String(v)}</code>
            : k === "mode" ? <b data-step-mode>{MODE_AR[String(v)] ?? String(v)}</b> : String(v)}
        </span>))}
      {s.ai_url && s.params?.mode === "offline" && <span data-step-ai-url>الرابط كتبه المساعد: يُفحص «دون فتح» حتى تختار أنت طريقة أخرى في «عدّلها».</span>}
    </span>
  );
}

function StepRow({ base, s, tools, busy, act, canWork, next, ctx }: { base: string; s: Step; tools: Tool[]; busy: boolean; act: Act; canWork: boolean; next: boolean; ctx: Ctx }) {
  const [edit, setEdit] = useState(false);
  const [f, setF] = useState({ tool: s.tool, title: s.title, why: s.why, params: { ...s.params } });
  const tool = tools.find((t) => t.key === f.tool);
  const done = s.status === "accepted" || s.status === "skipped";
  const sug = s.suggestion || (s.helper?.ok ? { title: "رأي الوكيل المساعد", note: s.helper.findings } : null);
  return (
    <li className="row" style={{ flexDirection: "column", alignItems: "stretch", gap: 4, borderInlineStart: "3px solid var(--line, #ccc)", paddingInlineStart: 10 }} data-plan-step={s.n}>
      <span><b>{s.n}. {s.title}</b> <span className={`pill ${PILL[s.status] ?? "p-n"}`} data-step-status={s.status}>{s.status_ar}</span>{s.edited && <span className="mu" style={{ fontSize: 12 }}> (عدّلتها)</span>}</span>
      <span className="mu" style={{ fontSize: 13 }}>{[s.tool_name !== s.title ? s.tool_name : "", s.why].filter(Boolean).join(" — ")}</span>
      <StepParams s={s} tools={tools} />
      {s.result?.summary && <span style={{ fontSize: 14 }} data-step-result>{s.result.summary}</span>}
      {s.result?.open && <Link to={s.result.open} target="_blank" className="btn sm" style={{ alignSelf: "flex-start" }}>افتح الأداة</Link>}
      {(s.result?.details?.links ?? []).length > 0 && <span style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        {s.result!.details!.links!.map((x) => <a key={x.url} href={x.url} target="_blank" rel="noreferrer noopener" className="btn sm">{x.name}</a>)}</span>}
      {s.helper && !s.helper.ok && s.helper.status === "done" && <span className="msg err">{s.helper.error || "لم يرد الوكيل المساعد."}</span>}
      {s.helper?.ok && <span style={{ fontSize: 14 }}>رأي الوكيل ({s.helper.engine}): {s.helper.findings}{s.helper.to_check.length > 0 && <><br /><span className="mu">يحتاج تأكدًا: {s.helper.to_check.join("؛ ")}</span></>}</span>}
      {sug && s.status !== "accepted" && <span className="mu" style={{ fontSize: 13 }} data-step-suggestion>دليل مقترح: {sug.title}</span>}
      {/* نُفّذت ولم تجد شيئًا يُرفق: يُقال ذلك صراحة، ولا يظهر «اقبله دليلًا» (r6 #7) */}
      {s.status === "done" && !sug && s.kind === "auto" && <span className="mu" style={{ fontSize: 13 }} data-step-no-evidence>لا دليل يُرفق من هذه الخطوة. النتيجة نفسها تبقى في سجل الخطة.</span>}
      {s.status === "accepted" && <span className="mu" style={{ fontSize: 13 }}>أُضيف دليلًا (دون درجة: الدرجة لك).</span>}
      {canWork && !done && !edit && (
        <span style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          {/* بعد التنفيذ: «اقبله دليلًا» هو الفعل التالي، و«أعد التنفيذ» ثانوي (r1 #10) */}
          {sug && <button type="button" className="btn sm pri" disabled={busy} onClick={() => act(() => api(`${base}/steps/${s.n}/accept`, { method: "POST", body: {} }), "أُضيف الدليل إلى الشائعة.", true)} data-step-accept>اقبله دليلًا</button>}
          {s.status === "proposed" && <button type="button" className={`btn sm${next ? " pri" : ""}`} disabled={busy} onClick={() => act(() => api(`${base}/steps/${s.n}/run`, { method: "POST" }), "نُفّذت الخطوة.")} data-step-run>نفّذ هذه الخطوة</button>}
          {(s.status === "done" || s.status === "failed" || s.status === "blocked") && <button type="button" className="btn sm" disabled={busy} onClick={() => act(() => api(`${base}/steps/${s.n}/run`, { method: "POST" }), "أُعيد تنفيذ الخطوة.")} data-step-rerun>أعد التنفيذ</button>}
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
          {tool && <ParamFields tool={tool} params={f.params} ctx={ctx} onChange={(params) => setF({ ...f, params })} />}
          <span style={{ display: "flex", gap: 6 }}>
            <button className="btn sm pri" disabled={busy}>احفظ الخطوة</button>
            <button type="button" className="btn sm" onClick={() => setEdit(false)}>إلغاء</button>
          </span>
        </form>)}
    </li>);
}

/** معاملات الخطوة بأنواعها (r6 #6): لا يكتب الصحفي «offline» ولا «yyyy-mm-dd» ولا رقم الملف. */
export function ParamFields({ tool, params, ctx, onChange }: { tool: Tool; params: Record<string, string>; ctx: Ctx; onChange: (p: Record<string, string>) => void }) {
  const set = (k: string, v: string) => onChange({ ...params, [k]: v });
  const entries = Object.entries(tool.params);
  const field = (k: string): Field => tool.fields?.[k] ?? { type: "text" };
  const row = ([k, label]: [string, string]) => {
    const fd = field(k);
    if (fd.type === "choice") {
      const val = params[k] || fd.default || "";
      return (
        <fieldset key={k} className="row" style={{ gap: 10, flexWrap: "wrap", border: 0, padding: 0, margin: 0 }} data-param={k}>
          <legend className="mu" style={{ fontSize: 13 }}>{label}</legend>
          {(fd.choices ?? []).map(([v, ar, hint]) => (
            <label key={v} className="row" style={{ gap: 4 }} title={hint}><input type="radio" name={`p-${tool.key}-${k}`} value={v} checked={val === v} onChange={() => set(k, v)} />{ar}</label>))}
          {(fd.choices ?? []).find((c) => c[0] === val)?.[2] && <span className="mu" style={{ fontSize: 12, flexBasis: "100%" }}>{(fd.choices ?? []).find((c) => c[0] === val)![2]}</span>}
        </fieldset>);
    }
    if (fd.type === "date") return <DateField key={k} label={label} value={params[k] ?? ""} onChange={(v) => set(k, v)} />;
    if (fd.type === "place") {
      return (
        <label key={k} className="fld" data-param={k}>{label}
          <select className="inp" value={params[k] ?? ""} onChange={(e) => {
            const c = ctx.cities.find((x) => x.name === e.target.value);
            onChange({ ...params, [k]: e.target.value, ...(c ? { lat: String(c.lat), lon: String(c.lon) } : {}) });
          }}>
            <option value="">اختر المدينة…</option>
            {ctx.cities.map((c) => <option key={c.name} value={c.name}>{c.name}</option>)}
          </select>
          <span className="mu" style={{ fontSize: 12 }}>تُملأ الإحداثيات من المدينة. لمكان أدق افتح «إحداثيات دقيقة».</span></label>);
    }
    if (fd.type === "media") {
      return (
        <label key={k} className="fld" data-param={k}>{label}
          <select className="inp" value={params[k] ?? ""} onChange={(e) => set(k, e.target.value)}>
            <option value="">نص الشائعة (دون ملف)</option>
            {ctx.media.map((m) => <option key={m.id} value={String(m.id)}>{m.title}</option>)}
          </select>
          {!ctx.media.length && <span className="mu" style={{ fontSize: 12 }}>لا صورة ولا فيديو مرفقًا بالشائعة بعد: يُبحث بالنص.</span>}</label>);
    }
    return (
      <label key={k} className="fld">{label}
        <input className="inp" dir={fd.type === "url" || fd.type === "number" ? "ltr" : "auto"} inputMode={fd.type === "number" ? "decimal" : undefined}
          value={params[k] ?? ""} onChange={(e) => set(k, e.target.value)} data-param={k} /></label>);
  };
  const basic = entries.filter(([k]) => !field(k).advanced);
  const adv = entries.filter(([k]) => field(k).advanced);
  return <>
    {basic.map(row)}
    {adv.length > 0 && <details><summary className="mu">إحداثيات دقيقة (اختياري)</summary>{adv.map(row)}</details>}
  </>;
}
