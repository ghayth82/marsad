// لوحات أدوات المكتب على بطاقة الشائعة: المتحدث (مكتب الانتخابات)، حق الرد، المخاطر القانونية، الحدث الجاري،
// و«انسخ للمقال» وصفحة «كيف تحققنا» العامة برمز QR.
import QRCode from "qrcode";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, apiForm } from "../../api";
import { INTERNAL_WARNING, internalHost, usePublicBase } from "../../lib/publicUrl";
import { useCan } from "../../session";
import { DateField } from "../../ui/DateField";
import { useLoad, useSubmit } from "../../ui/LoadState";

type M = { k: "ok" | "err" | "warn"; t: string } | null;
const Msg = ({ m }: { m: M }) => (m ? <div className={`msg ${m.k}`} role={m.k === "err" ? "alert" : "status"}>{m.t}</div> : null);

type Desk = {
  speaker: { entity_id: number; name: string; role: string; district: string; list_name: string } | null;
  suggestions: { entity_id: number; name: string }[]; roles: string[];
  reply_right: { needed: boolean; applies: boolean; recorded: boolean; speaker: string; label: string; message: string };
  held: boolean; legal_count: number; crisis: { id: number; title: string }[];
  page: { active: boolean; path: string; url?: string; views: number; corrected?: boolean; corrected_hint?: string } | null; pages: { verdict_pages: boolean; tip_form: boolean }; approved: boolean;
};
type Risk = { id: number; kind: string; kind_ar: string; title: string; details: string; received: string; has_file: boolean; file_name: string;
  review: string; review_ar: string; hold: boolean; status: string; by: string; created: string };

function useDesk(cid: number) {
  return useLoad(() => api<Desk>(`/api/claims/${cid}/desk`), [cid], { keep: true });
}

export function DeskWorkPanels({ cid }: { cid: number }) {
  const l = useDesk(cid);
  const d = l.data;
  if (!d) return null;
  return (
    <>
      {d.reply_right.needed && (
        <div className="msg warn" role="note" data-reply-right>
          <b>حق الرد:</b> الحكم «{d.reply_right.label}» وصاحب الادّعاء معروف ({d.reply_right.speaker}). {d.reply_right.message}
        </div>
      )}
      <SpeakerPanel cid={cid} d={d} onDone={l.reload} />
      {d.crisis.length > 0 && <div className="msg" data-crisis-member>هذه الشائعة من {d.crisis.map((e, i) => <span key={e.id}>{i ? "، " : ""}الحدث الجاري <Link to={`/crisis/${e.id}`}>«{e.title}»</Link></span>)}.</div>}
      <LegalPanel cid={cid} held={d.held} onDone={l.reload} />
    </>
  );
}

function SpeakerPanel({ cid, d, onDone }: { cid: number; d: Desk; onDone: () => unknown }) {
  const can = useCan();
  const [name, setName] = useState("");
  const [m, setM] = useState<M>(null);
  const [busy, submit] = useSubmit();
  const link = (body: object) => submit(async () => {
    try { await api(`/api/claims/${cid}/speaker`, { method: "PUT", body }); setM({ k: "ok", t: "رُبط صاحب الادّعاء." }); setName(""); onDone(); }
    catch (x) { setM({ k: "err", t: (x as Error).message }); }
  });
  const work = can("claims.create") || can("verdicts.propose") || can("verdicts.approve");
  return (
    <section className="card" aria-label="صاحب الادّعاء" data-speaker-panel>
      <h2>صاحب الادّعاء (مكتب الانتخابات)</h2>
      {d.speaker ? (
        <div className="row"><span className="f"><Link to={`/election/${d.speaker.entity_id}`}><b>{d.speaker.name}</b></Link><br />
          <span className="mu">{[d.speaker.role, d.speaker.district, d.speaker.list_name].filter(Boolean).join(" · ") || "دون صفة بعد"}</span></span>
          {work && <button className="btn sm" onClick={() => submit(async () => { await api(`/api/claims/${cid}/speaker`, { method: "DELETE" }); onDone(); })}>فك الربط</button>}</div>
      ) : <span className="mu">اربط القائل بمرشح أو نائب أو وزير، فتظهر الشائعة في صفحته الداخلية. سجل داخلي لا يُنشر.</span>}
      {work && !d.speaker && (
        <>
          {d.suggestions.map((s) => <button key={s.entity_id} className="btn sm" onClick={() => link({ entity_id: s.entity_id })}>اربط بـ «{s.name}»</button>)}
          <div className="row" style={{ gap: 6 }}>
            <input className="inp f" value={name} onChange={(e) => setName(e.target.value)} placeholder="اسم المتحدث" aria-label="اسم المتحدث" />
            <button className="btn sm" disabled={busy || name.trim().length < 2} onClick={() => link({ name })}>اربط</button>
          </div>
        </>
      )}
      <Msg m={m} />
    </section>
  );
}

function LegalPanel({ cid, held, onDone }: { cid: number; held: boolean; onDone: () => unknown }) {
  const can = useCan();
  const editor = can("verdicts.approve");
  const l = useLoad(() => api<{ risks: Risk[]; kinds: Record<string, string>; reviews: Record<string, string>; disclaimer: string }>(`/api/claims/${cid}/legal`), [cid], { keep: true });
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ kind: "notice", title: "", details: "", received: "", hold: false, review: "" });
  const [file, setFile] = useState<File | null>(null);
  const [m, setM] = useState<M>(null);
  const [busy, submit] = useSubmit();
  const add = () => submit(async () => {
    const fd = new FormData();
    Object.entries(f).forEach(([k, v]) => fd.append(k, String(v)));
    if (file) fd.append("file", file);
    try { await apiForm(`/api/claims/${cid}/legal`, fd); setM({ k: "ok", t: "سُجّل." }); setOpen(false); setFile(null); setF({ ...f, title: "", details: "" }); l.reload(); onDone(); }
    catch (x) { setM({ k: "err", t: (x as Error).message }); }
  });
  const upd = (id: number, body: object, ok: string) => submit(async () => {
    try { await api(`/api/legal/${id}`, { method: "PUT", body }); setM({ k: "ok", t: ok }); l.reload(); onDone(); } catch (x) { setM({ k: "err", t: (x as Error).message }); }
  });
  const risks = l.data?.risks ?? [];
  return (
    <section className="card" aria-label="المخاطر القانونية" data-legal>
      <div className="row"><h2 className="f">المخاطر القانونية</h2>{held && <span className="pill p-ac">حفظ قانوني</span>}</div>
      <span className="mu">إنذارات وشكاوى ومراجعة محامٍ. «الحفظ القانوني» يمنع محو أي شيء مرتبط بالشائعة في مدد الاحتفاظ. {l.data?.disclaimer}</span>
      {risks.map((r) => (
        <div key={r.id} className="row" data-risk>
          <span className="f"><b>{r.title}</b>{r.status === "closed" && <span className="mu"> (مغلق)</span>}<br />
            <span className="mu">{r.kind_ar}{r.received ? ` · استُلم ${r.received}` : ""} · مراجعة المحامي: {r.review_ar}{r.by ? ` · ${r.by}` : ""}</span>
            {r.details && <><br /><span className="mu">{r.details}</span></>}</span>
          {r.has_file && <a className="btn sm" href={`/api/legal/${r.id}/file`}>الوثيقة</a>}
          {r.review !== "done" && <button className="btn sm" onClick={() => upd(r.id, { review: r.review === "requested" ? "done" : "requested" }, "حُفظ.")}>{r.review === "requested" ? "تمت المراجعة" : "اطلب مراجعة محامٍ"}</button>}
          {editor && <button className="btn sm" onClick={() => upd(r.id, { hold: !r.hold }, r.hold ? "رُفع الحفظ القانوني." : "وُضع حفظ قانوني.")}>{r.hold ? "ارفع الحفظ" : "حفظ قانوني"}</button>}
          {editor && <button className="btn sm" onClick={() => upd(r.id, { close: r.status === "open" }, r.status === "open" ? "أُغلق." : "أُعيد فتحه.")}>{r.status === "open" ? "أغلقه" : "أعد فتحه"}</button>}
        </div>
      ))}
      {!open ? <button className="btn sm" style={{ alignSelf: "flex-start" }} onClick={() => setOpen(true)}>سجّل إنذارًا أو شكوى</button> : (
        <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          <div className="two">
            <label className="fld">النوع<select className="inp" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
              {Object.entries(l.data?.kinds ?? {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
            <DateField label="تاريخ الاستلام" value={f.received} onChange={(v) => setF({ ...f, received: v })} />
          </div>
          <label className="fld">العنوان<input className="inp" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} placeholder="إنذار من محامي الشركة" /></label>
          <label className="fld">التفاصيل<textarea className="inp" rows={3} value={f.details} onChange={(e) => setF({ ...f, details: e.target.value })} /></label>
          <label className="fld">نسخة الوثيقة (تُحفظ مشفّرة)<input type="file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>
          {editor && <label className="row" style={{ gap: 6 }}><input type="checkbox" checked={f.hold} onChange={(e) => setF({ ...f, hold: e.target.checked })} /> ضع «حفظًا قانونيًا» الآن</label>}
          <div className="row" style={{ gap: 6 }}><button className="btn sm pri" disabled={busy} onClick={add}>سجّل</button><button className="btn sm" onClick={() => setOpen(false)}>إلغاء</button></div>
        </div>
      )}
      <Msg m={m} />
    </section>
  );
}

// ---------- النشر ----------

export function DeskPublishPanels({ cid }: { cid: number }) {
  const l = useDesk(cid);
  const d = l.data;
  if (!d || !d.approved) return null;
  return (
    <>
      <ArticleSnippet cid={cid} />
      <VerdictPagePanel cid={cid} d={d} onDone={l.reload} />
    </>
  );
}

function ArticleSnippet({ cid }: { cid: number }) {
  const [url, setUrl] = useState("");
  const [s, setS] = useState<{ html: string; has_claimreview: boolean; missing: string; note: string; validators?: { rich_results?: string; schema?: string } } | null>(null);
  const [m, setM] = useState<M>(null);
  const [busy, submit] = useSubmit();
  const build = () => submit(async () => {
    setM(null);
    try { setS(await api(`/api/claims/${cid}/article-snippet?url=${encodeURIComponent(url)}`)); } catch (x) { setS(null); setM({ k: "err", t: (x as Error).message }); }
  });
  return (
    <section className="card" aria-label="انسخ للمقال" data-snippet>
      <h2>انسخ للمقال</h2>
      <span className="mu">نص جاهز لمحرر موقعكم (ووردبريس وغيره): الحكم والحقيقة أولًا، و«كيف تحققنا»، وClaimReview مضمَّن حين يوجد رابط المقال. لا يُنشر شيء آليًا.</span>
      <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
        <input className="inp" dir="ltr" style={{ flex: "1 1 240px" }} value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://… رابط المقال المنشور (اختياري)" aria-label="رابط المقال المنشور" />
        <button className="btn sm" disabled={busy} onClick={build}>جهّز النص</button>
      </div>
      {s && <>
        {!s.has_claimreview && <div className="msg warn">{s.missing}</div>}
        {s.validators?.rich_results && <span className="mu" style={{ fontSize: 12 }}>بعد نشر المقال افحصه:{" "}
          <a href={s.validators.rich_results} target="_blank" rel="noreferrer noopener">Rich Results Test</a> ·{" "}
          <a href={s.validators.schema} target="_blank" rel="noreferrer noopener">Schema validator</a></span>}
        <textarea className="inp" dir="rtl" rows={8} readOnly value={s.html} aria-label="نص المقال بصيغة HTML" style={{ fontFamily: "monospace", fontSize: 12 }} />
        <button className="btn sm pri" style={{ alignSelf: "flex-start" }} onClick={() => navigator.clipboard?.writeText(s.html).then(() => setM({ k: "ok", t: "نُسخ. الصقه في محرر المقال (وضع HTML أو «نص»)." }), () => setM({ k: "warn", t: "انسخه يدويًا من المربع." }))}>انسخ</button>
      </>}
      <Msg m={m} />
    </section>
  );
}

function VerdictPagePanel({ cid, d, onDone }: { cid: number; d: Desk; onDone: () => unknown }) {
  const can = useCan();
  const [qr, setQr] = useState("");
  const [m, setM] = useState<M>(null);
  const [busy, submit] = useSubmit();
  const pb = usePublicBase();
  const url = d.page?.active ? (d.page.url && /^https?:/.test(d.page.url) ? d.page.url : pb.url(d.page.path)) : "";
  useEffect(() => { if (url) QRCode.toDataURL(url, { margin: 1, width: 280 }).then(setQr).catch(() => setQr("")); else setQr(""); }, [url]);
  const act = (method: string, ok: string) => submit(async () => {
    setM(null);
    try { await api(`/api/claims/${cid}/public-page`, { method }); setM({ k: "ok", t: ok }); onDone(); } catch (x) { setM({ k: "err", t: (x as Error).message }); }
  });
  return (
    <section className="card" aria-label="صفحة كيف تحققنا" data-verdict-page>
      <h2>صفحة «كيف تحققنا» للجمهور</h2>
      {!d.pages.verdict_pages ? <span className="mu">متوقفة. يفعّلها المدير من «الإدارة ← الصفحات العامة والطقس».</span> : <>
        <span className="mu">صفحة عامة لهذا الحكم برابط لا يُخمَّن: الحكم أولًا، و«كيف تحققنا»، والمصادر العامة، ورابط التصحيحات والبلاغات. لا أسماء صحفيين.</span>
        {url ? <>
          <a href={url} target="_blank" rel="noreferrer noopener" dir="ltr" style={{ wordBreak: "break-all" }}>{url}</a>
          {internalHost(url) && <div className="msg warn" role="note">{INTERNAL_WARNING}</div>}
          {d.page?.corrected && <div className="msg warn" role="status">{d.page.corrected_hint}
            {can("verdicts.approve") && <> <button className="btn sm" disabled={busy} onClick={() => act("POST", "حُدّثت الصفحة: الرابط نفسه يعرض الحكم المصحّح.")}>حدّث الصفحة</button></>}</div>}
          {qr && <img src={qr} alt="رمز QR لصفحة الحكم" width={140} height={140} style={{ alignSelf: "flex-start" }} />}
          <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
            <button className="btn sm" onClick={() => navigator.clipboard?.writeText(url).then(() => setM({ k: "ok", t: "نُسخ الرابط." }), () => undefined)}>انسخ الرابط</button>
            {qr && <a className="btn sm" href={qr} download={`رمز QR - صفحة الحكم ${cid}.png`}>نزّل رمز QR</a>}
            {can("verdicts.approve") && <button className="btn sm danger" disabled={busy} onClick={() => act("DELETE", "سُحبت الصفحة: تقول الآن «سُحب هذا الحكم». إن نشرتها ثانية تعود على الرابط نفسه.")}>اسحب الصفحة</button>}
          </div>
          <span className="mu" style={{ fontSize: 12 }}>شوهدت {d.page?.views ?? 0} مرة. ضع الرمز على بطاقة النتيجة أو في المنشور ليصل القارئ إلى المصادر.</span>
        </> : can("verdicts.approve") ? <button className="btn sm pri" style={{ alignSelf: "flex-start" }} disabled={busy} onClick={() => act("POST", "نُشرت صفحة الحكم.")}>انشر صفحة الحكم</button>
          : <span className="mu">ينشرها المحرّر.</span>}
      </>}
      <Msg m={m} />
    </section>
  );
}
