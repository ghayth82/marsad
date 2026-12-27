// ما يخرج للجمهور عن شائعة: فحص الخصوصية قبل النسخ والتنزيل، ومن وصله الحكم السابق بعد التصحيح، ومرسلو رسائل واتساب.
// القالب والنصوص من الخادم (public_out)؛ هنا القرار للمحرّر فقط: يستبدل الاسم أو يبقيه ثم يؤكد «راجعتُ الخصوصية».
import { useEffect, useState } from "react";
import { api } from "../api";

export type PrivacyName = { text: string; why: string; suggestion: string; parts: string[]; decision: string };
export type PublicPrivacy = { names: PrivacyName[]; open: number; flagged: number; reviewed: boolean; needs_review: boolean;
  hash: string; private_people: boolean; message: string; secret?: string };

const BY = ["مواطن", "مواطنة", "شخص"];

/** يُسجَّل أن نصًا عامًا نُسخ أو بطاقة نُزّلت، ليعرف «من وصله الحكم السابق» أين خرج إن صُحّح الحكم. */
export function noteCopied(cid: number, what: string) {
  api(`/api/claims/${cid}/copied?what=${encodeURIComponent(what)}`, { method: "POST" }).catch(() => undefined);
  dispatchEvent(new CustomEvent("marsad:copied", { detail: { cid, what } }));  // «هل نشرته؟ سجّل النشر» (r5 #9)
}

/** فحص الخصوصية لكل ما يخرج: الأسماء التي قد تكون لأشخاص عاديين، في نص الشائعة والشرح و«كيف تحققنا».
 * ما لم يُقرَّر فيه يُستبدل في النصوص تلقائيًا؛ النسخ والتنزيل بعد «راجعتُ الخصوصية». */
export function PrivacyGate({ cid, p, onChange }: { cid: number; p: PublicPrivacy; onChange: (p: PublicPrivacy) => void }) {
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  if (p.private_people) return <span className="mu" data-privacy-gate="auto">الشائعة تذكر أشخاصًا عاديين: تُحذف أسماؤهم آليًا من كل ما يخرج.</span>;
  if (!p.names.length && !p.secret) return null;
  const act = async (fn: () => Promise<PublicPrivacy>) => {
    setErr(""); setBusy(true);
    try { onChange(await fn()); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const decide = (name: string, by: string) => act(() => api<PublicPrivacy>(`/api/claims/${cid}/public-privacy`, { method: "POST", body: { name, by } }));
  return (
    <div className={`msg ${p.needs_review ? "warn" : "ok"}`} role="group" aria-label="فحص الخصوصية" data-privacy-gate={p.needs_review ? "open" : "done"}>
      <span><strong>فحص الخصوصية: </strong>{p.needs_review ? p.message : "راجعتَ الخصوصية. النسخ والتنزيل متاحان."}</span>
      <details open={p.needs_review}>
      <summary className="mu">{p.needs_review ? "الأسماء" : "الأسماء وقراراتك فيها"}</summary>
      <ul style={{ margin: 0, paddingInlineStart: 18, display: "flex", flexDirection: "column", gap: 6 }}>
        {p.names.map((n) => (
          <li key={n.text}>
            <b>{n.text}</b>{n.parts.length > 0 && <span className="mu"> — في {n.parts.join(" و")} · {n.why}</span>}
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 4 }}>
              {n.decision && n.decision !== "keep" && <span className="pill p-ok">يُستبدل بـ«{n.decision}»</span>}
              {n.decision === "keep" && <span className="pill p-n">يبقى ظاهرًا</span>}
              {!n.decision && <span className="pill p-warn">يُستبدل تلقائيًا بـ«{n.suggestion}» ما لم تقرر</span>}
              {BY.map((b) => <button key={b} type="button" className={`btn sm${n.decision === b ? " pri" : ""}`} disabled={busy}
                aria-pressed={n.decision === b} onClick={() => decide(n.text, b)}>استبدله بـ«{b}»</button>)}
              <button type="button" className={`btn sm${n.decision === "keep" ? " pri" : ""}`} disabled={busy} aria-pressed={n.decision === "keep"}
                onClick={() => decide(n.text, "keep")}>أبقِه (شخصية عامة أو بموافقته)</button>
            </div>
          </li>
        ))}
      </ul>
      </details>
      {p.needs_review && <button type="button" className="btn sm pri" disabled={busy || p.open > 0} style={{ alignSelf: "flex-start" }}
        onClick={() => act(() => api<PublicPrivacy>(`/api/claims/${cid}/public-privacy/confirm`, { method: "POST" }))}>راجعتُ الخصوصية</button>}
      {p.open > 0 && <span className="mu">قرّر في كل اسم أولًا (استبدله أو أبقِه).</span>}
      {err && <span className="msg err">{err}</span>}
    </div>
  );
}

/** اسم الجهة ورابط المقال: تنبيه صغير حين ينقص أحدهما. */
export function OutHints({ orgSetup, linkHint }: { orgSetup?: string; linkHint?: string }) {
  if (!orgSetup && !linkHint) return null;
  return <div className="mu" data-out-hints style={{ display: "flex", flexDirection: "column", gap: 2 }}>
    {orgSetup && <span>اسم الجهة غير مضبوط، فيظهر «فريق التحقق». {orgSetup}</span>}
    {linkHint && <span>{linkHint}</span>}
  </div>;
}

type ReachRow = { kind: string; label: string; status: string; done: boolean; action: string; link?: string; hint?: string; tip_id?: number; text?: string };

/** «من وصله الحكم السابق»: بعد التصحيح، صف لكل مكان خرج إليه الحكم القديم، بإجراء بضغطة. لا يُرسل شيء وحده. */
export function ReachPanel({ cid, canSend }: { cid: number; canSend: boolean }) {
  const [r, setR] = useState<{ corrected: boolean; line?: string; rows: ReachRow[] } | null>(null);
  const [msg, setMsg] = useState<{ k: string; t: string } | null>(null);
  const load = () => api<{ corrected: boolean; line?: string; rows: ReachRow[] }>(`/api/claims/${cid}/reach`).then(setR).catch(() => setR(null));
  useEffect(() => { load(); }, [cid]);  // eslint-disable-line react-hooks/exhaustive-deps
  if (!r?.corrected) return null;
  return (
    <section className="card" aria-labelledby={`reach-${cid}`} data-reach>
      <h2 id={`reach-${cid}`}>من وصله الحكم السابق</h2>
      <span className="mu">{r.line} أوصل التصحيح إلى كل من رأى الحكم القديم. لا يُرسل شيء دون ضغطتك.</span>
      {r.rows.map((x, i) => (
        <div key={i} className="row" style={{ alignItems: "flex-start", gap: 8 }}>
          <span className="f"><b>{x.label}</b><br /><span className="mu">{x.status}{x.hint ? ` — ${x.hint}` : ""}</span></span>
          {x.done && <span className="pill p-ok">تم</span>}
          {x.action === "send_tip" && x.tip_id && canSend && <button type="button" className="btn sm pri" onClick={async () => {
            setMsg(null);
            try { await api(`/api/tips/${x.tip_id}/reply/send`, { method: "POST", body: {} }); setMsg({ k: "ok", t: "أُرسل التصحيح لصاحب البلاغ." }); load(); }
            catch (e) { setMsg({ k: "err", t: (e as Error).message }); }
          }}>أرسل التصحيح</button>}
          {(x.action === "bulletin" || x.action === "article") && x.link && <a className="btn sm" href={x.link} target={x.action === "article" ? "_blank" : undefined}
            rel="noreferrer noopener">{x.action === "article" ? "افتح المقال لتحديثه" : "افتح النشرة"}</a>}
        </div>
      ))}
      {msg && <div className={`msg ${msg.k}`} role="status">{msg.t}</div>}
    </section>
  );
}

type Sender = { position: number; label: string; stored: string; others: number[]; can_reveal: boolean };

/** مرسلو رسالة واتساب الملصوقة: «المرسل 1» دون رقمه، وهل أرسل شائعات أخرى، وإظهار الرقم لمن يمنحه المدير ذلك. */
export function SendersPanel({ cid }: { cid: number }) {
  const [s, setS] = useState<{ senders: Sender[]; can_view: boolean; store: string } | null>(null);
  const [shown, setShown] = useState<Record<number, string>>({});
  const [err, setErr] = useState("");
  const [why, setWhy] = useState("");  // سبب الإظهار: مكتوب، ويصل إلى بقية المدراء والمحرّرين (K2)
  useEffect(() => { api<{ senders: Sender[]; can_view: boolean; store: string }>(`/api/claims/${cid}/senders`).then(setS).catch(() => setS(null)); }, [cid]);
  if (!s?.senders.length) return null;
  return (
    <div className="mu" data-senders style={{ display: "flex", flexDirection: "column", gap: 4 }}>
      {s.senders.map((x) => (
        <span key={x.position}>
          {x.label} (رسالة واتساب ملصوقة): {x.stored === "encrypted" ? "الرقم محفوظ مشفّرًا ومخفي" : "بصمة فقط، دون الرقم"}
          {x.others.length > 0 && <> · أرسل أيضًا: {x.others.map((o, i) => <span key={o}>{i ? "، " : ""}<a href={`/claims/${o}`}>#{o}</a></span>)}</>}
          {shown[x.position] && <> · <b dir="ltr">{shown[x.position]}</b></>}
          {x.can_reveal && !shown[x.position] && <> <input className="inp" style={{ width: 220, display: "inline-block" }} aria-label="سبب إظهار الرقم"
            placeholder="سبب الإظهار (يُسجَّل ويصل للمدراء)" value={why} onChange={(e) => setWhy(e.target.value)} /> <button type="button" className="btn sm" disabled={why.trim().length < 5} onClick={async () => {
            setErr("");
            try {
              const r = await api<{ senders: { position: number; sender: string }[] }>(`/api/claims/${cid}/senders/reveal`, { method: "POST", body: { position: x.position, reason: why.trim() } });
              setShown({ ...shown, ...Object.fromEntries(r.senders.map((y) => [y.position, y.sender])) });
            } catch (e) { setErr((e as Error).message); }
          }}>أظهر الرقم (يُسجَّل)</button></>}
        </span>
      ))}
      {err && <span className="msg err">{err}</span>}
    </div>
  );
}

/** شائعة أرسلها شريك عبر الواجهة البرمجية: «بانتظار الفرز» حتى يقبلها محرّر فتدخل قائمة الصحفيين. */
export function TriageBar({ cid, canDecide, onDone }: { cid: number; canDecide: boolean; onDone: () => void }) {
  const [err, setErr] = useState("");
  const act = async (accept: boolean) => {
    setErr("");
    try { await api(`/api/claims/${cid}/triage`, { method: "POST", body: { accept, note: accept ? "" : "رُفضت عند الفرز" } }); onDone(); }
    catch (e) { setErr((e as Error).message); }
  };
  return (
    <div className="msg warn" role="group" aria-label="الفرز" data-triage>
      <span>أرسلها شريك عبر الواجهة البرمجية، وهي «بانتظار الفرز»: لا تظهر في قائمة الصحفيين قبل أن يقبلها محرّر.</span>
      {canDecide && <div style={{ display: "flex", gap: 6 }}>
        <button type="button" className="btn sm pri" onClick={() => act(true)}>اقبلها للتحقق</button>
        <button type="button" className="btn sm" onClick={() => act(false)}>ارفضها</button>
      </div>}
      {err && <span className="msg err">{err}</span>}
    </div>
  );
}
