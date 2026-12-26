// «ترجم»: ترجمة مادة أو دليل بلغة أجنبية بالمساعد الذكي. الأصل والترجمة جنبًا إلى جنب، وتُحفظ الترجمة مع المادة.
// إن ترجمت عدة محركات بشكل مختلف تُعرض الترجمات كلها ويختار الصحفي.
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";
import { useSubmit } from "../ui/LoadState";
import { GlossaryNote, GlossaryPropose, type GlossaryViolation } from "./Glossary";
import "../styles/desk.css";

type Cand = { run_id: number; engine: string; text: string; source_lang: string; notes: string; merge?: boolean; glossary?: GlossaryViolation[] };
type T = { id: number; status: "pending" | "ready" | "choose" | "failed"; source_lang: string; source_lang_ar: string; target_lang: string; target_lang_ar: string;
  original: string; translated: string; engine: string; error: string; truncated: boolean; chosen: boolean; candidates: Cand[];
  failed_engines?: { engine: string; error: string }[]; glossary?: GlossaryViolation[]; glossary_text?: string; glossary_used?: number };
type State = { source_lang: string; source_lang_ar: string; needs: boolean; translation: T | null;
  assistant: { ready: boolean; can_run: boolean; message: string } };

const POLL_MS = 1500;
const POLL_MAX = 120;

export function TranslatePanel({ kind, id, compact = false }: { kind: "item" | "evidence"; id: number; compact?: boolean }) {
  const [s, setS] = useState<State | null>(null);
  const [open, setOpen] = useState(!compact);
  const [msg, setMsg] = useState("");
  const [edit, setEdit] = useState<string | null>(null);
  // نص من تحقيق ومحرك سحابي (إن سمح المدير): يُسأل الصحفي عن السبب قبل الإرسال، ويُسجَّل
  const [reason, setReason] = useState<{ text: string; ask: string } | null>(null);
  const [busy, submit] = useSubmit();
  const polls = useRef(0);
  const load = useCallback(() => api<State>(`/api/translate/${kind}/${id}`).then((x) => { setS(x); return x; }).catch(() => null), [kind, id]);
  useEffect(() => { setS(null); setEdit(null); setMsg(""); load(); }, [load]);
  const pending = s?.translation?.status === "pending";
  useEffect(() => {
    if (!pending) { polls.current = 0; return; }
    const t = setTimeout(() => { polls.current += 1; if (polls.current < POLL_MAX) load(); else setMsg("تأخر المساعد في الرد. حدّث الصفحة بعد قليل، أو اضغط «ترجم» من جديد."); }, POLL_MS);
    return () => clearTimeout(t);
  }, [pending, s, load]);
  if (!s) return null;
  const t = s.translation;
  if (!t && !s.needs) return null;  // نص عربي بلا ترجمة: لا شيء يُعرض
  const start = (cloud_reason?: string) => submit(async () => {
    setMsg(""); setOpen(true);
    if (!s.assistant.ready) { setMsg(s.assistant.message); return; }
    try { await api(`/api/translate/${kind}/${id}`, { method: "POST", body: cloud_reason ? { cloud_reason } : {} }); setReason(null); await load(); }
    catch (x) {
      if (x instanceof ApiError && x.data?.needs_reason) setReason({ text: "", ask: x.message });
      else setMsg((x as Error).message);
    }
  });
  const choose = (body: { run_id?: number; text?: string }) => submit(async () => {
    setMsg("");
    try { await api(`/api/translate/${kind}/${id}/choose`, { method: "POST", body }); setEdit(null); await load(); }
    catch (x) { setMsg((x as Error).message); }
  });
  const label = `ترجم${s.source_lang_ar && s.needs ? ` (من ${s.source_lang_ar})` : ""}`;
  if (compact && !open) {
    return (
      <span style={{ display: "inline-flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
        {t?.status === "ready"
          ? <button type="button" className="btn sm" onClick={() => setOpen(true)}>اعرض الترجمة</button>
          : s.assistant.can_run && <button type="button" className="btn sm" onClick={() => start()} disabled={busy} data-translate={kind}>{label}</button>}
        {msg && <span className="msg warn" role="status">{msg}</span>}
      </span>
    );
  }
  return (
    <section className="tr-box" aria-label="الترجمة" data-translation={kind}>
      <div className="desk-head">
        <h3 style={{ flex: 1, fontSize: 15 }}>الترجمة{t?.status === "ready" && <span className="mu" style={{ fontWeight: 400 }}> · من {t.source_lang_ar} إلى {t.target_lang_ar}</span>}</h3>
        {s.assistant.can_run && (!t || t.status !== "pending") && (
          <button type="button" className="btn sm" onClick={() => start()} disabled={busy} data-translate={kind}>{t ? "أعد الترجمة" : label}</button>)}
        {t?.status === "ready" && edit === null && <button type="button" className="btn sm" onClick={() => setEdit(t.translated)}>عدّل الترجمة</button>}
        {compact && <button type="button" className="btn sm" onClick={() => setOpen(false)}>طيّ</button>}
      </div>
      {!t && !msg && <span className="mu">النص {s.source_lang_ar ? `بـ${s.source_lang_ar}` : "بلغة أجنبية"}. اضغط «ترجم» ليترجمه المساعد الذكي، فيظهر الأصل والترجمة جنبًا إلى جنب وتُحفظ الترجمة هنا.</span>}
      {!s.assistant.can_run && !t && <span className="mu">{s.assistant.message}</span>}
      {msg && <div className="msg warn" role="alert">{msg}</div>}
      {reason && (
        <form className="msg warn" role="alert" onSubmit={(e) => { e.preventDefault(); start(reason.text); }} style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          <span>{reason.ask}</span>
          <label className="fld">سبب الإرسال<input className="inp" value={reason.text} maxLength={300} onChange={(e) => setReason({ ...reason, text: e.target.value })} placeholder="مثلًا: النموذج المحلي لا يعرف هذه اللغة" /></label>
          <span style={{ display: "flex", gap: 6 }}>
            <button className="btn sm pri" disabled={reason.text.trim().length < 5 || busy}>أرسل للترجمة</button>
            <button type="button" className="btn sm" onClick={() => setReason(null)}>إلغاء</button>
          </span>
        </form>
      )}
      {t?.status === "pending" && <div className="mu" role="status" aria-busy="true">يترجم المساعد الذكي… تبقى الصفحة تعمل، وتظهر الترجمة هنا حين تجهز.</div>}
      {t?.status === "failed" && <div className="msg err" role="alert">{t.error} اضغط «أعد الترجمة» للمحاولة مرة أخرى.</div>}
      {t && t.status !== "failed" && (t.failed_engines ?? []).map((f) => (
        <span key={f.engine} className="msg warn" role="status" data-failed-engine={f.engine} title={f.error || undefined}>
          تعذّر جزء من المساعد الذكي ({f.engine})؛ ما تراه من الأجزاء الأخرى فقط.
        </span>))}
      {t?.truncated && <span className="mu" style={{ fontSize: 13 }}>النص طويل: تُرجم أوله فقط (12 ألف حرف).</span>}
      {t?.status === "choose" && <>
        <div className="msg warn" role="status"><b>ترجمات المساعد الذكي مختلفة — القرار لك.</b> اختر الترجمة التي تُحفظ، أو عدّل إحداها.</div>
        <div className="tr-cands">
          {t.candidates.map((c) => (
            <div key={`${c.run_id}-${c.engine}`} data-candidate={c.engine}>
              <b>{c.engine}</b>
              <div className="tr-text" dir="auto">{c.text}</div>
              {c.notes && <span className="mu" style={{ fontSize: 13 }}>ملاحظة المساعد: {c.notes}</span>}
              {!!c.glossary?.length && <span className="msg warn" style={{ fontSize: 13 }} data-glossary-violations={c.glossary.length}>لم يحترم {c.glossary.length === 1 ? "مصطلحًا واحدًا" : c.glossary.length === 2 ? "مصطلحين" : `${c.glossary.length} مصطلحات`} من القاموس: {c.glossary.slice(0, 3).map((v) => `«${v.term}»`).join("، ")}</span>}
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                <button type="button" className="btn sm pri" disabled={busy} onClick={() => choose({ run_id: c.run_id })}>اعتمد هذه</button>
                <button type="button" className="btn sm" onClick={() => setEdit(c.text)}>عدّلها</button>
              </div>
            </div>
          ))}
        </div>
      </>}
      {(t?.status === "ready" || t?.status === "choose") && (
        <div className="tr-side">
          <div><span className="mu">الأصل ({t.source_lang_ar})</span><div className="tr-text" dir="auto" lang={t.source_lang || undefined}>{t.original}</div></div>
          <div>
            <span className="mu">الترجمة{t.engine && t.status === "ready" ? ` · ${t.engine}` : ""}</span>
            {edit !== null ? (
              <form className="desk-form" onSubmit={(e) => { e.preventDefault(); choose({ text: edit }); }}>
                <textarea className="inp" rows={10} aria-label="الترجمة" value={edit} onChange={(e) => setEdit(e.target.value)} />
                <div style={{ display: "flex", gap: 6 }}>
                  <button className="btn sm pri" disabled={busy || !edit.trim()}>احفظ الترجمة</button>
                  <button type="button" className="btn sm" onClick={() => setEdit(null)}>إلغاء</button>
                </div>
              </form>
            ) : t.status === "ready" ? <div className="tr-text" dir="auto">{t.translated}</div> : <span className="mu">اختر ترجمة من الأعلى.</span>}
          </div>
        </div>
      )}
      {t?.status === "ready" && edit === null && <GlossaryNote items={t.glossary} text={t.glossary_text} />}
      {t?.status === "ready" && <span className="mu" style={{ fontSize: 13 }}>ترجمة آلية للفهم والبحث؛ راجعها قبل الاقتباس منها.
        {!!t.glossary_used && ` روعي فيها ${t.glossary_used === 1 ? "مصطلح واحد" : t.glossary_used === 2 ? "مصطلحان" : `${t.glossary_used} مصطلحات`} من «قاموس المصطلحات».`}</span>}
      {t && t.status !== "pending" && <GlossaryPropose sourceLang={t.source_lang} targetLang={t.target_lang} />}
    </section>
  );
}
