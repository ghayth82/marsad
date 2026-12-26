// على بطاقة الادّعاء: المحافظة والموضوع (لخريطة الشائعات)، و«كيف تحققنا» بعد اعتماد الحكم.
import { useEffect, useState } from "react";
import { api, ApiError } from "../../api";
import { fmtDateTimeAr } from "../../lib/i18n";
import { useCan } from "../../session";
import { useSubmit } from "../../ui/LoadState";
import "../../styles/observatory.css";

type Place = { governorate: string; topic: string; auto_governorate: string; auto_topic: string; manual: boolean;
  matched: { governorate?: string[]; topic?: string[] }; governorates: string[]; topics: string[]; places?: string[];
  dims?: { topic: string; source: string; origin: string }; dim_options?: { topic: string[]; source: string[]; origin: string[] } };
type Answer = { engine: string; ok: boolean; text: string; problem: string };
type How = { available: boolean; reason?: string; text: string; template_text: string; source: string; status: "draft" | "approved";
  approved_by: string; approved_at: string | null; updated_at: string | null; can_edit: boolean; assistant: boolean; warning?: string;
  ai: { done: boolean; answers: Answer[]; differ: boolean } | null; privacy?: { text: string; why: string; suggestion: string }[] };
type Msg = { k: string; t: string } | null;

export function ObservatoryPanels({ c }: { c: { id: number; history: { status: string }[] } }) {
  const approved = c.history.some((v) => v.status === "approved");
  return <><ClaimPlace cid={c.id} /><PrivacyFlag cid={c.id} />{approved && <HowWeVerified cid={c.id} key={c.history.length} />}</>;
}

/** «يذكر أشخاصًا عاديين»: تُحذف أسماؤهم تلقائيًا من كل ما يُنشر عن الادّعاء (النشرة والصفحات العامة). */
export function PrivacyFlag({ cid }: { cid: number }) {
  const can = useCan();
  const edit = can("claims.create") || can("verdicts.propose") || can("verdicts.approve");
  const [p, setP] = useState<{ private_people: boolean; suspects: { text: string }[]; confidential?: boolean; case_linked?: boolean;
    sample?: boolean } | null>(null);
  const [err, setErr] = useState("");
  const [busy, submit] = useSubmit();
  useEffect(() => { api<typeof p>(`/api/claims/${cid}/privacy`).then(setP).catch(() => setP(null)); }, [cid]);
  if (!p) return null;
  const put = (body: object) => submit(async () => {
    setErr("");
    try { setP(await api(`/api/claims/${cid}/privacy`, { method: "PUT", body })); }
    catch (e) { setErr((e as Error).message); }
  });
  // رفع «سرية» للمحرّر وحده (الخادم يفرضه)
  const unlock = can("verdicts.approve");
  return (
    <section className="card" aria-labelledby={`pv-${cid}`}>
      <h2 id={`pv-${cid}`}>الخصوصية فيما يُنشر</h2>
      <label className="chk"><input type="checkbox" checked={p.private_people} disabled={!edit || busy}
        onChange={(e) => put({ private_people: e.target.checked })} />
        <span>يذكر أشخاصًا عاديين: تُستبدل أسماؤهم بـ«مواطن» أو «مواطنة» في النشرة والصفحات العامة</span></label>
      <label className="chk"><input type="checkbox" checked={!!p.confidential} data-testid="claim-confidential"
        disabled={!edit || busy || (!!p.confidential && !unlock)}
        onChange={(e) => put({ confidential: e.target.checked })} />
        <span>سرية: لا تخرج إلى الشركاء ولا صفحة عامة ولا النشرة، والمساعد السحابي يسألك قبل إرسالها</span></label>
      {p.confidential && !unlock && <span className="mu">يرفع علامة «سرية» المحرّر وحده.</span>}
      {p.case_linked && <span className="mu" data-testid="claim-case-linked">مرتبطة بتحقيق (صفحة أو دليل من تحقيق): تُعامل كالسرية، والمساعد يستعمل النموذج المحلي إن قرر المدير ذلك.</span>}
      {p.sample && <span className="mu">من المساحة التجريبية: لا تخرج من البرنامج أبدًا.</span>}
      {!!p.suspects.length && <span className="mu">أسماء قد تكون لأشخاص عاديين: {p.suspects.map((x) => x.text).join("، ")}. الهواتف والبريد والأرقام الخاصة تُحذف دائمًا.</span>}
      {err && <span className="err" role="alert">{err}</span>}
    </section>
  );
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
      {(p.places?.length ?? 0) > 1 && <span className="mu">يُعدّ في الخريطة في: {p.places!.join("، ")}.</span>}
      {edit && (
        <details>
          <summary className="mu">محافظات أخرى تذكرها الشائعة</summary>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
            {p.governorates.map((g) => (
              <label key={g} className="chk"><input type="checkbox" checked={(p.places ?? []).includes(g)} disabled={busy}
                onChange={(e) => put({ places: e.target.checked ? [...(p.places ?? []), g] : (p.places ?? []).filter((x) => x !== g) })} />{g}</label>
            ))}
          </div>
        </details>
      )}
      {p.dims && p.dim_options && (
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          {([["topic", "الموضوع العام"], ["source", "نوع المصدر"], ["origin", "المنشأ"]] as const).map(([k, ar]) => (
            <label key={k} className="fld" style={{ flex: "1 1 120px" }}>{ar}
              <select className="inp" value={p.dims![k]} disabled={!edit || busy} onChange={(e) => put({ dims: { [k]: e.target.value } })}>
                {p.dim_options![k].map((x) => <option key={x}>{x}</option>)}</select></label>
          ))}
        </div>
      )}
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
  const [pv, setPv] = useState(false);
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
      <span className="mu">{SRC[h.source] ?? ""}{h.status === "approved" && ` · المعتمِد: ${h.approved_by} في ${fmtDateTimeAr(h.approved_at)}`}</span>
      {h.status !== "approved" && !!h.privacy?.length && (
        <div className="msg warn" role="note">
          في الشرح أسماء قد تكون لأشخاص عاديين: {h.privacy.map((x, i) => <span key={x.text}>{i > 0 && "، "}<mark>{x.text}</mark></span>)}. استبدلها بـ«{h.privacy[0].suggestion}» أو «شخص»، أو أبقِها إن كانت لشخصية عامة.
          {h.can_edit && <label className="chk"><input type="checkbox" checked={pv} onChange={(e) => setPv(e.target.checked)} /><span><b>راجعتُ الخصوصية</b></span></label>}
        </div>
      )}
      {h.can_edit && (
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          <button className="btn sm pri" disabled={busy || !dirty} onClick={() => save(text)}>حفظ</button>
          {h.status !== "approved"
            ? <button className="btn sm" disabled={busy || dirty || (!!h.privacy?.length && !pv)} title={dirty ? "احفظ التعديل أولًا" : h.privacy?.length && !pv ? "راجع الأسماء وضع علامة «راجعتُ الخصوصية»" : undefined}
                onClick={() => call(() => api<How>(`/api/claims/${cid}/howwe/approve`, { method: "POST", body: { approve: true, base_updated_at: h.updated_at ?? "", privacy_checked: pv } }), "اعتُمد. يظهر الآن في بطاقة النتيجة والنشرة والتقرير.")}>اعتمد الشرح</button>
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
