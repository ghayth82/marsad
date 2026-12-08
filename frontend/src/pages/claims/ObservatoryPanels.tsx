// على بطاقة الادّعاء: المحافظة والموضوع (لخريطة الشائعات)، و«كيف تحققنا» بعد اعتماد الحكم.
import { useEffect, useState } from "react";
import { api, ApiError } from "../../api";
import { fmtDateTimeAr } from "../../lib/i18n";
import { useCan } from "../../session";
import { useSubmit } from "../../ui/LoadState";
import "../../styles/observatory.css";

type Place = { governorate: string; topic: string; auto_governorate: string; auto_topic: string; manual: boolean;
  matched: { governorate?: string[]; topic?: string[] }; governorates: string[]; topics: string[] };
type Answer = { engine: string; ok: boolean; text: string; problem: string };
type How = { available: boolean; reason?: string; text: string; template_text: string; source: string; status: "draft" | "approved";
  approved_by: string; approved_at: string | null; updated_at: string | null; can_edit: boolean; assistant: boolean; warning?: string;
  ai: { done: boolean; answers: Answer[]; differ: boolean } | null };
type Msg = { k: string; t: string } | null;

export function ObservatoryPanels({ c }: { c: { id: number; history: { status: string }[] } }) {
  const approved = c.history.some((v) => v.status === "approved");
  return <><ClaimPlace cid={c.id} />{approved && <HowWeVerified cid={c.id} key={c.history.length} />}</>;
}

export function ClaimPlace({ cid }: { cid: number }) {
  const can = useCan();
  const edit = can("claims.create") || can("verdicts.propose") || can("verdicts.approve");
  const [p, setP] = useState<Place | null>(null);
  const [msg, setMsg] = useState<Msg>(null);
  const [busy, submit] = useSubmit();
  useEffect(() => { api<Place>(`/api/claims/${cid}/place`).then(setP).catch(() => setP(null)); }, [cid]);
  if (!p) return null;
  const put = (body: object) => submit(async () => {
    setMsg(null);
    try { setP(await api<Place>(`/api/claims/${cid}/place`, { method: "PUT", body })); setMsg({ k: "ok", t: "حُفظ." }); }
    catch (e) { setMsg({ k: "err", t: (e as Error).message }); }
  });
  const why = [...(p.matched.governorate ?? []), ...(p.matched.topic ?? [])];
  return (
    <section className="card" aria-labelledby={`pl-${cid}`}>
      <h2 id={`pl-${cid}`}>المكان والموضوع</h2>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <label className="fld" style={{ flex: "1 1 130px" }}>المحافظة
          <select className="inp" value={p.governorate} disabled={!edit || busy} onChange={(e) => put({ governorate: e.target.value })}>
            <option value="">غير محددة</option>{p.governorates.map((g) => <option key={g}>{g}</option>)}</select></label>
        <label className="fld" style={{ flex: "1 1 130px" }}>الموضوع
          <select className="inp" value={p.topic} disabled={!edit || busy} onChange={(e) => put({ topic: e.target.value })}>
            <option value="">غير محدد</option>{p.topics.map((t) => <option key={t}>{t}</option>)}</select></label>
      </div>
      <span className="mu">{p.manual ? "حددهما الصحفي." : why.length ? `اقتراح من النص (${why.join("، ")}). غيّره إن لم يكن صحيحًا.` : "لم يُعثر في النص على اسم مكان؛ اختر المحافظة إن عرفتها."}</span>
      {p.manual && edit && (p.auto_governorate !== p.governorate || p.auto_topic !== p.topic) &&
        <button className="btn sm" style={{ alignSelf: "flex-start" }} onClick={() => put({ reset: true })} disabled={busy}>
          عُد إلى الاقتراح ({p.auto_governorate || "بلا محافظة"} · {p.auto_topic || "بلا موضوع"})</button>}
      {msg && <div className={`msg ${msg.k}`} role="status">{msg.t}</div>}
    </section>
  );
}

const SRC: Record<string, string> = { template: "من القالب", assistant: "بصياغة المساعد", manual: "بتحرير الصحفي" };

export function HowWeVerified({ cid }: { cid: number }) {
  const [h, setH] = useState<How | null>(null);
  const [text, setText] = useState("");
  const [msg, setMsg] = useState<Msg>(null);
  const [busy, submit] = useSubmit();
  const [waiting, setWaiting] = useState(false);
  const load = () => api<How>(`/api/claims/${cid}/howwe`).then((x) => { setH(x); setText(x.text); return x; });
  useEffect(() => { load().catch(() => setH(null)); }, [cid]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!waiting) return;
    const t = setInterval(() => load().then((x) => { if (x.ai?.done) setWaiting(false); }).catch(() => setWaiting(false)), 1500);
    return () => clearInterval(t);
  }, [waiting]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!h || !h.available) return null;
  const dirty = text.trim() !== h.text.trim();
  const call = (fn: () => Promise<How>, ok: string) => submit(async () => {
    setMsg(null);
    try { const x = await fn(); setH(x); setText(x.text); setMsg({ k: x.warning ? "warn" : "ok", t: x.warning ? `${ok} ${x.warning}` : ok }); }
    catch (e) { setMsg({ k: "err", t: (e as Error).message }); if (e instanceof ApiError && e.status === 409) load().catch(() => {}); }
  });
  const save = (t: string, source = "manual") => call(() => api<How>(`/api/claims/${cid}/howwe`, { method: "PUT", body: { text: t, source } }), "حُفظ. راجعه ثم اعتمده.");
  const answers = h.ai?.answers.filter((a) => a.ok) ?? [];
  return (
    <section className="card" aria-labelledby={`hw-${cid}`}>
      <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
        <h2 id={`hw-${cid}`} style={{ flex: 1 }}>كيف تحققنا</h2>
        <span className={`pill ${h.status === "approved" ? "p-ok" : "p-warn"}`}>{h.status === "approved" ? "معتمد" : "مسودة"}</span>
      </div>
      <span className="mu">شرح بسيط للجمهور، يُكتب من الأدلة وخطوات العمل. لا يدخل بطاقة النتيجة ولا النشرة ولا التقرير إلا بعد اعتماده.</span>
      <textarea className="inp" rows={6} value={text} disabled={!h.can_edit} onChange={(e) => setText(e.target.value)} aria-label="نص «كيف تحققنا»"
        style={{ height: "auto", padding: 10 }} />
      <span className="mu">{SRC[h.source] ?? ""}{h.status === "approved" && ` · اعتمده ${h.approved_by} في ${fmtDateTimeAr(h.approved_at)}`}</span>
      {h.can_edit && (
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          <button className="btn sm pri" disabled={busy || !dirty} onClick={() => save(text)}>حفظ</button>
          {h.status !== "approved"
            ? <button className="btn sm" disabled={busy || dirty} title={dirty ? "احفظ التعديل أولًا" : undefined}
                onClick={() => call(() => api<How>(`/api/claims/${cid}/howwe/approve`, { method: "POST", body: { approve: true, base_updated_at: h.updated_at ?? "" } }), "اعتُمد. يظهر الآن في بطاقة النتيجة والنشرة والتقرير.")}>اعتمد الشرح</button>
            : <button className="btn sm" disabled={busy}
                onClick={() => call(() => api<How>(`/api/claims/${cid}/howwe/approve`, { method: "POST", body: { approve: false } }), "أُعيد مسودة.")}>أعده مسودة</button>}
          <button className="btn sm" disabled={busy} onClick={() => call(() => api<How>(`/api/claims/${cid}/howwe/template`, { method: "POST" }), "كُتب من جديد من الأدلة الحالية.")}>أعد كتابته من الأدلة</button>
          {h.assistant && <button className="btn sm" disabled={busy || waiting} onClick={() => submit(async () => {
            setMsg(null);
            try { setH(await api<How>(`/api/claims/${cid}/howwe/assistant`, { method: "POST" })); setWaiting(true); }
            catch (e) { setMsg({ k: "err", t: (e as Error).message }); }
          })}>{waiting ? "المساعد يكتب…" : "اطلب صياغة أسلس من المساعد"}</button>}
        </div>
      )}
      {h.ai && h.ai.done && (
        <div className="ob-ai" role="status">
          {h.ai.differ && <div className="msg warn">اختلفت صياغات المحركات. اقرأها كلها واختر ما تراه أدق، أو اكتب بنفسك. القرار لك.</div>}
          {answers.map((a, i) => (
            <div key={i} className="ob-ai-one">
              <span className="mu">{a.engine}:</span>
              <p>{a.text}</p>
              {h.can_edit && <button className="btn sm" onClick={() => save(a.text, "assistant")} disabled={busy}>استعمل هذه الصياغة</button>}
            </div>
          ))}
          {h.ai.answers.filter((a) => !a.ok).map((a, i) => <span key={`x${i}`} className="mu">{a.engine}: {a.problem}</span>)}
          <span className="mu">تأكد أن الصياغة لم تضف شيئًا غير موجود في الأدلة قبل اعتمادها.</span>
        </div>
      )}
      {msg && <div className={`msg ${msg.k}`} role="status">{msg.t}</div>}
    </section>
  );
}
