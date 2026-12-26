// معايير النشر على بطاقة الادّعاء: خطوات العمل، إشعار التصحيح، لماذا اخترنا الادّعاء والتواصل مع صاحبه،
// رابط المقال المنشور (ClaimReview)، البيان التوضيحي، والحزمة الجاهزة للنشر. لا شيء يُنشر وحده.
import { DateField } from "../../ui/DateField";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../../api";
import { ExportMenu, fileNameFrom, savedLabel } from "../../components/ExportMenu";
import { fmtDateTimeAr } from "../../lib/i18n";
import { useSubmit } from "../../ui/LoadState";
import "../../styles/claims-standards.css";

export type Glossary = { glossary: { term: string; kind: "core" | "sub"; of?: string; definition: string; example: string }[]; sublabels: Record<string, string[]> };
let glossaryP: Promise<Glossary> | null = null;
/** المسرد والتصنيفات الفرعية مرة واحدة لكل جلسة صفحة. */
export function loadGlossary(): Promise<Glossary> {
  if (!glossaryP) glossaryP = api<Glossary>("/api/claims/glossary").catch((e) => { glossaryP = null; throw e; });
  return glossaryP;
}

/** التصنيفات الفرعية التي تصح مع الحكم المختار. */
export function sublabelsFor(g: Glossary | null, label: string): string[] {
  if (!g || !label) return [];
  return Object.entries(g.sublabels).filter(([, of]) => of.includes(label)).map(([k]) => k);
}

export const labelFull = (v: { label: string; sublabel?: string } | null | undefined) => (v ? (v.sublabel ? `${v.label} (${v.sublabel})` : v.label) : "");

// ---------- خطوات العمل ----------

export type Step = { n: number; label: string; state: "done" | "now" | "todo" | "skipped" };
/** حالة الخطوة بكلمة يقرؤها قارئ الشاشة (العلامة وحدها لا تكفي). */
export const STEP_STATE_AR: Record<Step["state"], string> = { done: "تمّ", now: "الآن", todo: "لم يبدأ", skipped: "تُخطّيت" };

/** «١ الأدلة ← ٢ الحكم ← ٣ قبل النشر ← ٤ الاعتماد»: أين وصل الادّعاء. */
export function steps(c: { evidence: unknown[]; proposals?: unknown[]; has_approved: boolean }, prepublishReady: boolean | null): Step[] {
  const hasEv = c.evidence.length > 0;
  const proposed = (c.proposals?.length ?? 0) > 0;
  const approved = c.has_approved && !proposed;
  const st = (done: boolean, now: boolean): Step["state"] => (done ? "done" : now ? "now" : "todo");
  return [
    // حكم دون أي دليل: خطوة الأدلة «تُخطّيت» لا «تمّت»، فلا يظن أحد أن الحكم مسنود
    { n: 1, label: "الأدلة", state: !hasEv && (proposed || approved) ? "skipped" : st(hasEv, !hasEv) },
    { n: 2, label: "الحكم", state: st(proposed || approved, hasEv && !proposed && !approved) },
    { n: 3, label: "قبل النشر", state: st(approved || (proposed && !!prepublishReady), proposed && !prepublishReady) },
    { n: 4, label: "الاعتماد", state: st(approved, proposed && !!prepublishReady) },
  ];
}

const AR_DIGITS = "٠١٢٣٤٥٦٧٨٩";
export function ProgressStrip({ list }: { list: Step[] }) {
  return (
    <ol className="claim-steps" aria-label="خطوات التحقق">
      {list.map((s, i) => (
        <li key={s.n} className={`st-${s.state}`} aria-current={s.state === "now" ? "step" : undefined}>
          <span className="n" aria-hidden>{s.state === "done" ? "✓" : s.state === "skipped" ? "–" : AR_DIGITS[s.n]}</span>{s.label}
          <span className="sr-only">: {STEP_STATE_AR[s.state]}</span>
          {s.state === "skipped" && <span className="mu" style={{ fontSize: 12 }} aria-hidden> (تُخطّيت)</span>}
          {i < list.length - 1 && <span className="arr" aria-hidden>←</span>}
        </li>
      ))}
    </ol>
  );
}

// ---------- إشعار التصحيح ----------

export function CorrectionNotice({ line }: { line?: string | null }) {
  if (!line) return null;
  return <div className="msg warn" role="note" data-correction><b>{line}</b> <Link to="/tools/corrections">سجل التصحيحات</Link></div>;
}

// ---------- لماذا اخترنا الادّعاء، والتواصل مع صاحبه ----------

type Contact = { date?: string; channel?: string; result?: string; note?: string; skip?: string; at?: string };
const CHANNELS: Record<string, string> = { phone: "هاتف", email: "بريد", message: "رسالة على منصة", visit: "زيارة", other: "أخرى" };
const RESULTS: Record<string, string> = { replied: "ردّ", no_reply: "لم يردّ", declined: "رفض التعليق", unreachable: "تعذّر الوصول إليه" };

export function IfcnPanel({ cid, why, prefill, contact, can, onDone }: { cid: number; why: { text?: string; at?: string }; prefill: string; contact: Contact; can: boolean; onDone: () => unknown }) {
  const [text, setText] = useState(why.text || prefill);
  const [ct, setCt] = useState<Contact>(contact);
  const [msg, setMsg] = useState<{ k: string; t: string } | null>(null);
  const [busy, submit] = useSubmit();
  const save = (body: object, ok: string) => submit(async () => {
    setMsg(null);
    try { await api(`/api/claims/${cid}/standards`, { method: "PUT", body }); setMsg({ k: "ok", t: ok }); await onDone(); }
    catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  });
  return (
    <section className="card" aria-label="لماذا اخترنا الشائعة والتواصل مع صاحبها" data-ifcn>
      <h2>لماذا اخترنا هذه الشائعة؟</h2>
      <span className="mu">يظهر في تقرير الشائعة. مقترح من بيانات الانتشار؛ عدّله بكلماتك.</span>
      <textarea className="inp" rows={2} dir="auto" value={text} disabled={!can} onChange={(e) => setText(e.target.value)} aria-label="لماذا اخترنا هذه الشائعة" />
      {can && <button className="btn sm" style={{ alignSelf: "flex-start" }} disabled={busy || text.trim().length < 5} onClick={() => save({ why: text }, "حُفظ سبب الاختيار.")}>احفظ السبب</button>}
      <h3>التواصل مع صاحب الشائعة</h3>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <DateField label="التاريخ" compact style={{ flex: "1 1 180px" }} disabled={!can} value={ct.date ?? ""} onChange={(v) => setCt({ ...ct, date: v })} />
        <label className="fld" style={{ flex: "1 1 140px" }}>الوسيلة<select className="inp" disabled={!can} value={ct.channel ?? ""} onChange={(e) => setCt({ ...ct, channel: e.target.value })}>
          <option value="">اختر…</option>{Object.entries(CHANNELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        <label className="fld" style={{ flex: "1 1 140px" }}>النتيجة<select className="inp" disabled={!can} value={ct.result ?? ""} onChange={(e) => setCt({ ...ct, result: e.target.value })}>
          <option value="">اختر…</option>{Object.entries(RESULTS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
      </div>
      <label className="fld">ما قاله (أو لماذا لم نتواصل معه)<input className="inp" dir="auto" disabled={!can} value={ct.note ?? ct.skip ?? ""} onChange={(e) => setCt({ ...ct, note: e.target.value })} /></label>
      {can && <button className="btn sm" style={{ alignSelf: "flex-start" }} disabled={busy}
        onClick={() => save({ contact_date: ct.date || null, contact_channel: ct.channel ?? "", contact_result: ct.result ?? "", contact_note: ct.note ?? "" }, "حُفظ التواصل.")}>احفظ التواصل</button>}
      {ct.at && <span className="mu" style={{ fontSize: 12 }}>آخر تحديث: {fmtDateTimeAr(ct.at)}</span>}
      {msg && <div className={`msg ${msg.k}`} role={msg.k === "err" ? "alert" : "status"}>{msg.t}</div>}
    </section>
  );
}

// ---------- رابط المقال المنشور وClaimReview ----------

type CRStatus = { ready: boolean; missing: string; published_url: string; inherited?: boolean; inherited_hint?: string;
  speaker?: string; speaker_type?: string; speaker_type_set?: string; lang?: string; lang_set?: string };
const SPEAKER_TYPES: [string, string][] = [["", "تلقائيًا من الاسم"], ["person", "شخص"], ["org", "جهة"], ["anon", "حساب مجهول (لا يُذكر)"]];
const LANGS: [string, string][] = [["", "تلقائيًا من الحروف"], ["ar", "العربية"], ["en", "الإنجليزية"]];

export function ClaimReviewPanel({ cid, status, cr, can, onDone }: { cid: number; status: CRStatus; cr: object | null; can: boolean; onDone: () => unknown }) {
  const [url, setUrl] = useState(status.published_url);
  const [msg, setMsg] = useState<{ k: string; t: string } | null>(null);
  const [busy, submit] = useSubmit();
  const saveMeta = (body: { speaker_type?: string; lang?: string }) => submit(async () => {
    setMsg(null);
    try { await api(`/api/claims/${cid}/standards`, { method: "PUT", body }); setMsg({ k: "ok", t: "حُفظ." }); await onDone(); }
    catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  });
  return (
    <section className="card" aria-label="لمواقع التحقق" data-claimreview>
      <h2>لمواقع التحقق ومحركات البحث</h2>
      <span className="mu">صيغة مفتوحة يقرؤها Google Fact Check Explorer ومحركات بحث وأدوات ذكاء اصطناعي أخرى وشركاؤكم. يُصدَّر برابط مقالكم المنشور للقراء فقط، لا برابط البرنامج.</span>
      <form style={{ display: "flex", gap: 8, flexWrap: "wrap" }} onSubmit={(e) => { e.preventDefault(); submit(async () => {
        setMsg(null);
        try { await api(`/api/claims/${cid}/published-url`, { method: "PUT", body: { url: url.trim() } }); setMsg({ k: "ok", t: "حُفظ رابط المقال." }); await onDone(); }
        catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
      }); }}>
        <input className="inp" dir="ltr" style={{ flex: "1 1 220px" }} placeholder="https://موقعكم/المقال" value={url} disabled={!can}
          onChange={(e) => setUrl(e.target.value)} aria-label="رابط المقال المنشور" />
        {can && <button className="btn sm" disabled={busy}>احفظ الرابط</button>}
      </form>
      {!status.ready && <div className="msg warn" role="note">{status.missing}</div>}
      {status.inherited_hint && <div className="msg" role="note" data-url-inherited>{status.inherited_hint}</div>}
      <div className="row" style={{ gap: 10, flexWrap: "wrap", alignItems: "end" }} data-cr-meta>
        {status.speaker && <label className="fld" style={{ width: 220 }}>نوع القائل («{status.speaker}»)
          <select className="inp" value={status.speaker_type_set ?? ""} disabled={!can || busy} onChange={(e) => saveMeta({ speaker_type: e.target.value })}>
            {SPEAKER_TYPES.map(([k, ar]) => <option key={k} value={k}>{ar}{!k && status.speaker_type ? ` (${SPEAKER_TYPES.find((x) => x[0] === status.speaker_type)?.[1] ?? ""})` : ""}</option>)}
          </select></label>}
        <label className="fld" style={{ width: 200 }}>لغة الشائعة
          <select className="inp" value={status.lang_set ?? ""} disabled={!can || busy} onChange={(e) => saveMeta({ lang: e.target.value })}>
            {LANGS.map(([k, ar]) => <option key={k} value={k}>{ar}{!k && status.lang ? ` (${status.lang === "en" ? "الإنجليزية" : "العربية"})` : ""}</option>)}
          </select></label>
      </div>
      {cr && <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} onClick={() => {
        const a = document.createElement("a");
        a.href = URL.createObjectURL(new Blob([JSON.stringify(cr, null, 1)], { type: "application/json" }));
        a.download = `ClaimReview - ادعاء ${cid}.json`; a.click(); URL.revokeObjectURL(a.href);
      }}>نزّل ملف مواقع التحقق</button>}
      {msg && <div className={`msg ${msg.k}`} role={msg.k === "err" ? "alert" : "status"}>{msg.t}</div>}
    </section>
  );
}

// ---------- البيان التوضيحي ----------

type Statement = { text?: string; approved?: boolean; batch_id?: number | null; approved_at?: string };
type Run = { id: number; engine: string; status: string; output: { statement?: string; notes?: string } | null; error: string };
type Batch = { id: number; status: string; runs: Run[] };

export function StatementPanel({ cid, st, aiReady, onDone }: { cid: number; st: Statement; aiReady: boolean; onDone: () => unknown }) {
  const [text, setText] = useState(st.text ?? "");
  const [msg, setMsg] = useState<{ k: string; t: string } | null>(null);
  const [batch, setBatch] = useState<Batch | null>(null);
  const [busy, submit] = useSubmit();
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => { setText(st.text ?? ""); }, [st.text]);
  const poll = (id: number) => api<Batch>(`/api/engines/batches/${id}`).then((b) => {
    setBatch(b);
    if (b.status !== "done" && b.status !== "error") timer.current = window.setTimeout(() => poll(id), 1500);
  }).catch(() => setBatch(null));
  useEffect(() => { if (st.batch_id) poll(st.batch_id); return () => window.clearTimeout(timer.current); }, [st.batch_id]); // eslint-disable-line react-hooks/exhaustive-deps
  const draft = (ai: boolean) => submit(async () => {
    setMsg(null); setBatch(null);
    try {
      const r = await api<Statement & { message?: string }>(`/api/claims/${cid}/statement/draft`, { method: "POST", body: { use_ai: ai } });
      setText(r.text ?? ""); if (r.message) setMsg({ k: "warn", t: r.message }); await onDone();
    } catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  });
  const save = (approve: boolean) => submit(async () => {
    setMsg(null);
    try { await api(`/api/claims/${cid}/statement`, { method: "PUT", body: { text, approve } }); setMsg({ k: "ok", t: approve ? "اعتُمدت المسودة. لم يُنشر شيء؛ نزّلها وانشرها بنفسك." : "حُفظت المسودة." }); await onDone(); }
    catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  });
  const ok = (batch?.runs ?? []).filter((r) => r.status === "ok" && r.output?.statement);
  const differ = new Set(ok.map((r) => r.output!.statement!.trim())).size > 1;
  return (
    <section className="card" aria-label="بيان توضيحي" data-statement>
      <h2>بيان توضيحي (للتواصل الحكومي)</h2>
      <span className="mu">مسودة من الحكم المعتمد: الحقيقة أولًا ثم ما يُتداول. تعدّلها وتعتمدها أنت؛ لا يُنشر شيء من البرنامج.</span>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <button className="btn sm" disabled={busy} onClick={() => draft(false)}>{st.text ? "مسودة جديدة من القالب" : "اكتب المسودة"}</button>
        {aiReady && <button className="btn sm" disabled={busy} onClick={() => draft(true)}>مسودة وحسّن صياغتها بالمساعد الذكي</button>}
      </div>
      {st.text !== undefined && <>
        <textarea className="inp" rows={8} dir="auto" style={{ height: "auto", padding: 10 }} value={text} onChange={(e) => setText(e.target.value)} aria-label="نص البيان" />
        {batch && batch.status !== "done" && batch.status !== "error" && <span className="mu">المساعد الذكي يعمل…</span>}
        {ok.length > 1 && (differ ? <div className="msg warn" role="status"><b>صياغات المساعد الذكي مختلفة؛ اختر أنت.</b></div>
          : <div className="msg" role="status">صياغات المساعد الذكي متطابقة. اقتراح لا قرار.</div>)}
        {ok.map((r) => (
          <div key={r.id} className="eng-run">
            <div className="hd"><b>{r.engine}</b>{r.output?.notes && <span className="mu" style={{ fontSize: 13 }}>{r.output.notes}</span>}</div>
            <span style={{ whiteSpace: "pre-wrap", fontSize: 14 }} dir="auto">{r.output!.statement}</span>
            <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} onClick={() => setText(r.output!.statement!)}>انقل صياغة {r.engine} إلى المسودة</button>
          </div>
        ))}
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
          <button className="btn sm" disabled={busy || text.trim().length < 20} onClick={() => save(false)}>احفظ</button>
          <button className="btn sm pri" disabled={busy || text.trim().length < 20} onClick={() => save(true)}>اعتمد المسودة</button>
          {st.approved && <span className="pill p-ok">معتمدة{st.approved_at ? ` · ${fmtDateTimeAr(st.approved_at)}` : ""}</span>}
          <ExportMenu href={`/api/claims/${cid}/statement/export`} title="البيان التوضيحي" label="تصدير البيان" formats={["docx", "text"]} />
        </div>
      </>}
      {msg && <div className={`msg ${msg.k}`} role={msg.k === "err" ? "alert" : "status"}>{msg.t}</div>}
    </section>
  );
}

// ---------- الحزمة الجاهزة للنشر ----------

/** زر واحد: ZIP فيه البطاقتان ونص المشاركة وتقرير Word وClaimReview (إن كان رابط المقال موجودًا). */
export function BundleButton({ cid, render }: { cid: number; render: () => Promise<{ square: Blob | null; story: Blob | null; link: string }> }) {
  const [busy, submit] = useSubmit();
  const [msg, setMsg] = useState<{ k: string; t: string } | null>(null);
  const go = () => submit(async () => {
    setMsg(null);
    try {
      const imgs = await render();
      const f = new FormData();
      if (imgs.square) f.append("square", imgs.square, "square.png");
      if (imgs.story) f.append("story", imgs.story, "story.png");
      f.append("link", imgs.link);
      const r = await fetch(`/api/claims/${cid}/bundle`, { method: "POST", credentials: "same-origin", headers: { "X-Marsad": "1" }, body: f });
      if (!r.ok) {
        const j = await r.json().catch(() => null);
        throw new ApiError(r.status, typeof j?.detail === "string" ? j.detail : "تعذّر تجهيز الحزمة.");
      }
      const blob = await r.blob();
      const name = fileNameFrom(r.headers.get("Content-Disposition"), `حزمة جاهزة للنشر - ادعاء ${cid}.zip`);
      const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name; a.click(); URL.revokeObjectURL(a.href);
      const note = r.headers.get("X-Marsad-Note");
      const s = savedLabel(r.headers.get("X-Marsad-Saved"));
      setMsg({ k: note ? "warn" : "ok", t: `نُزّلت الحزمة${s ? `، وحُفظت نسخة في: ${s.folder}` : ""}.${note ? ` ${decodeURIComponent(note)}` : ""}` });
    } catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  });
  return (
    <>
      <button type="button" className="btn sm pri" disabled={busy} onClick={go} data-bundle>{busy ? "تُجهَّز…" : "حزمة جاهزة للنشر"}</button>
      {msg && <div className={`msg ${msg.k}`} role={msg.k === "err" ? "alert" : "status"}>{msg.t}</div>}
    </>
  );
}
