// أدوات المكتب: فاحص الروابط، الحدث الجاري، مكتب الانتخابات، من الميدان، سجل المخاطر القانونية، حق الرد.
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { INTERNAL_WARNING, usePublicBase } from "../../lib/publicUrl";
import { api, apiForm } from "../../api";
import { ClaimPicker, type PickedClaim } from "../../components/ClaimPicker";
import { countAr, sizeAr, W } from "../../lib/i18n";
import { useCan } from "../../session";
import { askConfirm } from "../../ui/confirm";
import { DateField } from "../../ui/DateField";
import { LoadState, useLoad, useSubmit } from "../../ui/LoadState";
import { CHUNKED_ABOVE, chunkedUpload, type FieldItem, flush, formOf, idbStore, newId } from "./fieldQueue";
import { sha256File } from "../../lib/sha256";
import { saveData } from "../../lib/netsave";
import { ApiError, netStatus } from "../../api";

type M = { k: "ok" | "err" | "warn"; t: string } | null;
const Msg = ({ m }: { m: M }) => (m ? <div className={`msg ${m.k}`} role={m.k === "err" ? "alert" : "status"}>{m.t}</div> : null);
const STEP = { one: "خطوة", two: "خطوتان", few: "خطوات", many: "خطوة", fem: true };
const SHOT = { one: "لقطة", two: "لقطتان", few: "لقطات", many: "لقطة", fem: true };
const PAGE = { display: "flex", flexDirection: "column" as const, gap: 14, maxWidth: 900 };

// ---------- فاحص الروابط ----------

type Hop = { url: string; host: string; status: number | null; how: string; error?: string };
type Sig = { level: "ok" | "warn" | "info"; text: string };
export type LinkResult = { url: string; final: string; final_host: string; domain: string; short: boolean; hops: Hop[]; signals: Sig[];
  age: { ok: boolean; registered?: string; registered_ar?: string; age_days?: number; message?: string; source?: string };
  archive: string; grade: string; note: string; mode?: string; mode_ar?: string; opened_warning?: string;
  archived?: { ok: boolean; url?: string; date?: string; message?: string } | null };
const LINK_MODES: [string, string, string][] = [
  ["direct", "افتحه من البرنامج", "يتبع التحويلات ويعرف تاريخ التسجيل. صاحب الرابط قد يعرف أن أحدًا فتحه، ومن أين."],
  ["archive", "عبر الأرشيف", "لا يصل أي طلب إلى موقع الرابط: نسأل أرشيف الإنترنت عن نسخة محفوظة، ونحلّل شكل الرابط."],
  ["offline", "دون فتح", "تحليل شكل الرابط وحده (نطاقات مقلِّدة، «@»، حروف متشابهة) دون أي طلب."],
];

export function LinkCheck() {
  const can = useCan();
  const [url, setUrl] = useState("");
  const [r, setR] = useState<LinkResult | null>(null);
  const [m, setM] = useState<M>(null);
  const [claim, setClaim] = useState<PickedClaim | null>(null);
  const [mode, setMode] = useState("direct");
  const [busy, submit] = useSubmit();
  const run = (e: React.FormEvent) => { e.preventDefault(); setM(null); void submit(async () => {
    try { setR(await api<LinkResult>("/api/desk/link-check", { method: "POST", body: { url, mode } })); } catch (x) { setR(null); setM({ k: "err", t: (x as Error).message }); }
  }); };
  const attach = () => submit(async () => {
    try { const a = await api<{ claim_id: number }>("/api/desk/link-check/attach", { method: "POST", body: { url, mode, claim_id: claim!.id } }); setM({ k: "ok", t: `أُرفق الفحص دليلًا بدرجة «مؤشر» في الشائعة #${a.claim_id}.` }); }
    catch (x) { setM({ k: "err", t: (x as Error).message }); }
  });
  return (
    <section className="card" style={PAGE} aria-labelledby="lc-h" data-link-check>
      <h2 id="lc-h">افحص الرابط</h2>
      <span className="mu">الصق رابطًا وصلك في واتساب أو تيليغرام. يفتحه البرنامج بنفسه دون متصفحك ودون تشغيل أي شيفرة، وبترويسة متصفح عادية لا اسم البرنامج، ويريك إلى أين يأخذك ومنذ متى سُجّل موقعه وهل يقلّد موقعًا معروفًا.</span>
      <form onSubmit={run} className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <input className="inp" dir="ltr" style={{ flex: "1 1 260px" }} value={url} onChange={(e) => setUrl(e.target.value)} placeholder="bit.ly/3xYzAbc" aria-label="الرابط" />
        <button className="btn pri" disabled={busy || url.trim().length < 3}>{busy ? "يُفحص…" : "افحص الرابط"}</button>
      </form>
      <fieldset className="row" style={{ gap: 10, flexWrap: "wrap", border: 0, padding: 0, margin: 0 }} data-link-mode>
        <legend className="mu" style={{ fontSize: 13 }}>طريقة الفحص</legend>
        {LINK_MODES.map(([k, ar, hint]) => (
          <label key={k} className="row" style={{ gap: 4 }} title={hint}><input type="radio" name="lc-mode" value={k} checked={mode === k} onChange={() => setMode(k)} />{ar}</label>
        ))}
      </fieldset>
      <span className="mu" style={{ fontSize: 12 }}>{LINK_MODES.find((x) => x[0] === mode)?.[2]}</span>
      <Msg m={m} />
      {r && (
        <div style={{ display: "flex", flexDirection: "column", gap: 8 }} role="status" aria-label="نتيجة فحص الرابط">
          <span className="pill p-ac" style={{ alignSelf: "flex-start" }}>{r.grade}: لا يكفي وحده للحكم</span>
          <b>يصل إلى: <span dir="ltr">{r.domain || r.final_host}</span></b>
          {r.signals.map((s, i) => <div key={i} className={`msg ${s.level === "warn" ? "warn" : s.level === "ok" ? "ok" : ""}`} data-signal={s.level}>{s.text}</div>)}
          <div><b>تاريخ تسجيل النطاق: </b>{r.age.ok ? `${r.age.registered_ar} (${countAr(r.age.age_days ?? 0, W.day)}) — ${r.age.source}` : <span className="mu">{r.age.message}</span>}</div>
          <details open={r.hops.length > 1}>
            <summary>سلسلة التحويل ({countAr(r.hops.length, STEP)})</summary>
            <ol className="lc-hops">{r.hops.map((h, i) => <li key={i}><span dir="ltr" style={{ wordBreak: "break-all" }}>{h.url}</span>
              <span className="mu"> {h.status ? `· ${h.status}` : ""}{h.how ? ` · ${h.how}` : ""}{h.error ? ` · ${h.error}` : ""}</span></li>)}</ol>
          </details>
          {r.archived?.ok && r.archived.url && <a href={r.archived.url} target="_blank" rel="noreferrer noopener">افتح النسخة المحفوظة ({r.archived.date})</a>}
          <a href={r.archive} target="_blank" rel="noreferrer noopener">ابحث عن نسخة مؤرشفة منه (أرشيف الإنترنت)</a>
          {r.opened_warning && <span className="mu" style={{ fontSize: 12 }}>{r.opened_warning}</span>}
          <span className="mu" style={{ fontSize: 12 }}>{r.note}</span>
          {can("claims.create") && (
            <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              <ClaimPicker value={claim} onChange={setClaim} label="أرفق الفحص دليلًا في شائعة" />
              <button type="button" className="btn" disabled={!claim || busy} onClick={attach} style={{ alignSelf: "flex-start" }}>أرفق بالشائعة</button>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

// ---------- الحدث الجاري ----------

type CrisisLink = { id: number; kind: string; kind_ar: string; ref_id: number; title: string; link: string; extra: string; note: string };
type Suspect = { text: string; why: string; suggestion: string; estimate?: { label: string; pct: number } | null };
type Entry = { id: number; text: string; status: string; at: string; date: string; suspects?: Suspect[] };
type Event = { id: number; title: string; kind: string; kind_ar: string; status: string; known: string; unknown: string; public: boolean;
  public_path: string; created: string; counts: Record<string, number>; links?: CrisisLink[]; entries?: Entry[];
  rules?: { keywords: string[]; places: string[]; since: string };
  summary?: { approved: boolean; known: string; unknown: string; stale: boolean; suspects: Suspect[] } };

export function Crisis() {
  const { id } = useParams();
  return id ? <CrisisRoom id={Number(id)} /> : <CrisisList />;
}

function CrisisList() {
  const nav = useNavigate();
  const l = useLoad(() => api<{ events: Event[]; kinds: Record<string, string> }>("/api/crisis"), []);
  const [title, setTitle] = useState("");
  const [kind, setKind] = useState("");  // «اختر…»: لا نوع افتراضي (كان «عاصفة» لانهيار جسر، r5 #7)
  const [m, setM] = useState<M>(null);
  const [busy, submit] = useSubmit();
  const create = (e: React.FormEvent) => { e.preventDefault(); void submit(async () => {
    try { const ev = await api<Event>("/api/crisis", { method: "POST", body: { title, kind } }); nav(`/crisis/${ev.id}`); } catch (x) { setM({ k: "err", t: (x as Error).message }); }
  }); };
  return (
    <section className="card" style={PAGE} aria-labelledby="cr-h" data-crisis>
      <h2 id="cr-h">حدث جارٍ</h2>
      <span className="mu">في صباح حرب أو زلزال أو منخفض: غرفة واحدة تجمع شائعات الحدث وأخباره وبلاغاته وصوره، بملخص «ما نعرفه» و«ما لم يُتحقق منه بعد»، وتسليم للمناوبة.</span>
      <form onSubmit={create} className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <input className="inp" style={{ flex: "1 1 220px" }} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="منخفض 24 كانون الأول" aria-label="اسم الحدث" />
        <select className="inp" style={{ width: 170 }} value={kind} onChange={(e) => setKind(e.target.value)} aria-label="نوع الحدث">
          <option value="">اختر النوع…</option>
          {Object.entries(l.data?.kinds ?? {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        <button className="btn pri" disabled={busy || title.trim().length < 3 || !kind}>افتح غرفة الحدث</button>
      </form>
      <Msg m={m} />
      <LoadState l={l} what="الأحداث" />
      {l.data?.events.map((e) => (
        <Link key={e.id} to={`/crisis/${e.id}`} className="row" style={{ textDecoration: "none" }}>
          <span className="f"><b>{e.title}</b><br /><span className="mu">{e.kind_ar} · {e.created} · {countAr(e.counts.claim ?? 0, W.claim)}</span></span>
          <span className={`pill ${e.status === "active" ? "p-ac" : "p-n"}`}>{e.status === "active" ? "جارٍ" : "انتهى"}</span>
        </Link>
      ))}
      {l.data && !l.data.events.length && <span className="mu">لا أحداث بعد.</span>}
    </section>
  );
}

function CrisisRoom({ id }: { id: number }) {
  const can = useCan();
  const editor = can("verdicts.approve");
  const l = useLoad(() => api<Event>(`/api/crisis/${id}`), [id]);
  const [e, setE] = useState<Event | null>(null);
  useEffect(() => { if (l.data) setE(l.data); }, [l.data]);
  const [known, setKnown] = useState<string | null>(null);
  const [unknown, setUnknown] = useState<string | null>(null);
  const [kind, setKind] = useState("claim");
  const [ref, setRef] = useState("");
  const [claim, setClaim] = useState<PickedClaim | null>(null);
  const [line, setLine] = useState("");
  const [handover, setHandover] = useState("");
  const [m, setM] = useState<M>(null);
  const [busy, submit] = useSubmit();
  const pb = usePublicBase();
  const act = (fn: () => Promise<Event>, ok = "") => submit(async () => {
    setM(null);
    try { setE(await fn()); if (ok) setM({ k: "ok", t: ok }); } catch (x) { setM({ k: "err", t: (x as Error).message }); }
  });
  if (!e) return <LoadState l={l} what="الحدث" />;
  const put = (body: object, ok = "حُفظ.") => act(() => api<Event>(`/api/crisis/${id}`, { method: "PUT", body }), ok);
  const refId = kind === "claim" ? claim?.id : Number(ref);
  return (
    <div style={PAGE} data-crisis-room>
      <section className="card">
        <div className="row"><h2 className="f">{e.title}</h2><span className={`pill ${e.status === "active" ? "p-ac" : "p-n"}`}>{e.status === "active" ? "جارٍ" : "انتهى"}</span></div>
        <span className="mu">
          <select className="inp" style={{ width: 170, height: 30, display: "inline-block" }} value={e.kind} aria-label="نوع الحدث" data-crisis-kind
            onChange={(x) => put({ kind: x.target.value }, "غُيّر نوع الحدث.")}>
            {Object.entries(CRISIS_KINDS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
          {" "}· فُتح {e.created} · <Link to="/crisis">كل الأحداث</Link></span>
        <div className="two">
          <label className="fld">ما نعرفه (مؤكد)
            <textarea className="inp" rows={4} value={known ?? e.known} onChange={(x) => setKnown(x.target.value)} aria-label="ما نعرفه" /></label>
          <label className="fld">ما لم يُتحقق منه بعد
            <textarea className="inp" rows={4} value={unknown ?? e.unknown} onChange={(x) => setUnknown(x.target.value)} aria-label="ما لم يُتحقق منه بعد" /></label>
        </div>
        <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
          <button className="btn sm pri" disabled={busy || (known === null && unknown === null)} onClick={() => put({ known: known ?? e.known, unknown: unknown ?? e.unknown })}>احفظ الملخص</button>
          <button className="btn sm" onClick={() => submit(async () => setHandover((await api<{ text: string }>(`/api/crisis/${id}/handover`)).text))}>جهّز تسليم المناوبة</button>
          {(editor) && <button className="btn sm" onClick={() => put({ status: e.status === "active" ? "closed" : "active" }, e.status === "active" ? "أُغلق الحدث." : "أُعيد فتح الحدث.")}>{e.status === "active" ? "أنهِ الحدث" : "أعد فتحه"}</button>}
        </div>
        {editor && <div className="row" style={{ gap: 6, flexWrap: "wrap", alignItems: "center" }} data-crisis-summary>
          <span className="mu f" style={{ fontSize: 13 }}>{e.summary?.approved ? (e.summary.stale ? "الملخص تغيّر بعد اعتماده للصفحة العامة: اعتمده من جديد ليظهر الجديد." : "الملخص معتمد ويظهر أعلى الصفحة العامة.") : "الملخص لا يظهر للجمهور حتى يعتمده محرّر."}</span>
          <button className="btn sm" disabled={busy} onClick={() => act(async () => {
            try { return await api<Event>(`/api/crisis/${id}/summary/approve`, { method: "POST", body: {} }); }
            catch (err) { if (await askConfirm({ title: "مراجعة الخصوصية", message: `${(err as Error).message} هل راجعت الأسماء وتريد الاعتماد؟`, ok: "راجعتُ الخصوصية، اعتمد" })) return api<Event>(`/api/crisis/${id}/summary/approve`, { method: "POST", body: { privacy_ok: true } }); throw err; }
          }, "اعتُمد الملخص للصفحة العامة.")}>اعتمد الملخص للصفحة العامة</button>
          {e.summary?.approved && <button className="btn sm" disabled={busy} onClick={() => act(() => api<Event>(`/api/crisis/${id}/summary`, { method: "DELETE" }), "سُحب الملخص من الصفحة العامة.")}>اسحبه</button>}
        </div>}
        {handover && <><textarea className="inp" rows={8} readOnly value={handover} aria-label="تسليم المناوبة" />
          <button className="btn sm" style={{ alignSelf: "flex-start" }} onClick={() => navigator.clipboard?.writeText(handover).then(() => setM({ k: "ok", t: "نُسخ التسليم." }), () => undefined)}>انسخ التسليم</button></>}
        <Msg m={m} />
      </section>
      <CrisisRules id={id} e={e} busy={busy} put={put} onAdded={(x) => setE(x)} />
      <section className="card" aria-label="مواد الحدث">
        <h2>مواد الحدث</h2>
        <div className="row" style={{ gap: 6, flexWrap: "wrap", alignItems: "end" }}>
          <label className="fld" style={{ width: 150 }}>النوع
            <select className="inp" value={kind} onChange={(x) => setKind(x.target.value)}>
              <option value="claim">شائعة</option><option value="item">خبر مرصود</option><option value="tip">بلاغ</option><option value="media">صورة أو فيديو</option><option value="case">تحقيق</option>
            </select></label>
          {kind === "claim" ? <div style={{ flex: "1 1 260px" }}><ClaimPicker value={claim} onChange={setClaim} label="الشائعة" /></div>
            : <label className="fld" style={{ width: 140 }}>رقمه<input className="inp" dir="ltr" inputMode="numeric" value={ref} onChange={(x) => setRef(x.target.value.replace(/\D/g, ""))} /></label>}
          <button className="btn sm" disabled={busy || !refId} onClick={() => act(() => api<Event>(`/api/crisis/${id}/links`, { method: "POST", body: { kind, ref_id: refId } }), "أُضيف إلى الحدث.")}>أضف</button>
        </div>
        {e.links?.map((x) => (
          <div key={x.id} className="row" data-crisis-link>
            <span className="pill p-n">{x.kind_ar}</span>
            <span className="f">{x.link ? <Link to={x.link}>{x.title}</Link> : x.title}{x.extra ? <span className="mu"> · {x.extra}</span> : null}</span>
            <button className="btn sm" aria-label={`أزل ${x.title}`} onClick={() => act(() => api<Event>(`/api/crisis/${id}/links/${x.id}`, { method: "DELETE" }))}>أزل</button>
          </div>
        ))}
        {!e.links?.length && <span className="mu">لا مواد بعد. أضف شائعات الحدث وأخباره وبلاغاته هنا.</span>}
        <span className="mu" style={{ fontSize: 12 }}>شائعات الحدث تذكّرك قائمة «قبل النشر» فيها بالضحايا والقاصرين والصور القاسية.</span>
      </section>
      <section className="card" aria-label="الصفحة المتجددة">
        <h2>الصفحة المتجددة للجمهور</h2>
        <span className="mu">اكتب سطرًا، ويعتمده المحرّر بعد فحص الخصوصية، فيظهر في الصفحة العامة. لا يظهر غير المعتمد.</span>
        <div className="row" style={{ gap: 6 }}>
          <input className="inp f" value={line} onChange={(x) => setLine(x.target.value)} placeholder="لا صحة لـ… والصحيح أن…" aria-label="سطر جديد" />
          <button className="btn sm" disabled={busy || line.trim().length < 5} onClick={() => act(() => api<Event>(`/api/crisis/${id}/entries`, { method: "POST", body: { text: line } }), "أُضيف السطر، وينتظر اعتماد المحرّر.").then(() => setLine(""))}>أضف</button>
        </div>
        {e.entries?.map((x) => (
          <div key={x.id} className="row" data-entry={x.status}>
            <span className="mu" dir="ltr">{x.at}</span><span className="f">{x.text}</span>
            <span className={`pill ${x.status === "approved" ? "p-ok" : "p-n"}`}>{x.status === "approved" ? "منشور" : x.status === "withdrawn" ? "مسحوب" : "ينتظر الاعتماد"}</span>
            {editor && x.status === "draft" && !!x.suspects?.length && <EntryNames x={x} busy={busy} onApprove={(names) => act(() => api<Event>(`/api/crisis/entries/${x.id}/approve`, { method: "POST", body: { names } }), "اعتُمد السطر.")} />}
            {editor && x.status === "draft" && !x.suspects?.length && <button className="btn sm" onClick={() => act(async () => {
              try { return await api<Event>(`/api/crisis/entries/${x.id}/approve`, { method: "POST", body: {} }); }
              catch (err) { if (await askConfirm({ title: "مراجعة الخصوصية", message: `${(err as Error).message} هل راجعت الأسماء وتريد الاعتماد؟`, ok: "راجعتُ الخصوصية، اعتمد" })) return api<Event>(`/api/crisis/entries/${x.id}/approve`, { method: "POST", body: { privacy_ok: true } }); throw err; }
            }, "اعتُمد السطر.")}>اعتمد</button>}
            {editor && x.status === "approved" && <button className="btn sm" onClick={() => act(() => api<Event>(`/api/crisis/entries/${x.id}/withdraw`, { method: "POST" }), "سُحب السطر.")}>اسحب</button>}
          </div>
        ))}
        {editor && <label className="row" style={{ gap: 6 }}><input type="checkbox" checked={e.public} onChange={(x) => { const on = x.target.checked; setE({ ...e, public: on }); void act(async () => {
          try { return await api<Event>(`/api/crisis/${id}/public`, { method: "PUT", body: { public: on } }); } catch (err) { setE({ ...e, public: !on }); throw err; } }); }} />
          الصفحة العامة مفعّلة</label>}
        {e.public && <span>الرابط العام: <a href={e.public_path} target="_blank" rel="noreferrer noopener" dir="ltr">{pb.url(e.public_path)}</a></span>}
        {e.public && pb.internal(e.public_path) && <div className="msg warn" role="note">{INTERNAL_WARNING}</div>}
      </section>
    </div>
  );
}

/** سطر فيه أسماء مُبرزة: قرار في كل اسم كما في فحص خصوصية البطاقة («استبدله بـ«مواطن»» أو «أبقِه»)، ثم الاعتماد (r5 B9). */
function EntryNames({ x, busy, onApprove }: { x: Entry; busy: boolean; onApprove: (names: Record<string, string>) => void }) {
  const [names, setNames] = useState<Record<string, string>>({});
  const all = (x.suspects ?? []).every((n) => names[n.text]);
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 4, flexBasis: "100%" }} data-entry-names>
      {(x.suspects ?? []).map((n) => (
        <div key={n.text} className="row" style={{ gap: 6, flexWrap: "wrap", alignItems: "center" }}>
          <b>{n.text}</b><span className="mu" style={{ fontSize: 12 }}>{n.why}{n.estimate ? ` · ${n.estimate.label} ${n.estimate.pct}%` : ""}</span>
          <button type="button" className={`btn sm${names[n.text] === n.suggestion ? " pri" : ""}`} aria-pressed={names[n.text] === n.suggestion} onClick={() => setNames({ ...names, [n.text]: n.suggestion })}>استبدله بـ«{n.suggestion}»</button>
          <button type="button" className={`btn sm${names[n.text] === "keep" ? " pri" : ""}`} aria-pressed={names[n.text] === "keep"} onClick={() => setNames({ ...names, [n.text]: "keep" })}>أبقِه</button>
        </div>
      ))}
      <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} disabled={busy || !all} onClick={() => onApprove(names)}>{all ? "اعتمد السطر" : "قرّر في كل اسم ثم اعتمد"}</button>
    </div>
  );
}

// ---------- مكتب الانتخابات ----------

type Season = { name: string; election_day: string; silence_from: string; active: boolean; days_left?: number; election_day_ar?: string; silence_ar?: string; in_silence?: boolean };
type Speaker = { entity_id: number; name: string; role: string; district: string; list_name: string };
type SpeakerPage = Speaker & { note: string; claims: { id: number; text: string; verdict: string; date: string; link: string }[]; internal: string };

export function Election() {
  const can = useCan();
  const { id } = useParams();
  const [q, setQ] = useState("");
  const l = useLoad(() => api<{ season: Season; speakers: Speaker[]; roles: string[]; internal: string }>(`/api/election?q=${encodeURIComponent(q)}`), [q], { keep: true });
  const [s, setS] = useState<Season | null>(null);
  useEffect(() => { if (l.data) setS(l.data.season); }, [l.data]);
  const [weekly, setWeekly] = useState("");
  const [deb, setDeb] = useState({ title: "", speaker: "" });
  const [m, setM] = useState<M>(null);
  const [busy, submit] = useSubmit();
  const nav = useNavigate();
  const act = (fn: () => Promise<unknown>, ok: string) => submit(async () => { setM(null); try { await fn(); setM({ k: "ok", t: ok }); l.reload(); } catch (x) { setM({ k: "err", t: (x as Error).message }); } });
  if (id) return <SpeakerView eid={Number(id)} roles={l.data?.roles ?? []} />;
  return (
    <div style={PAGE} data-election>
      <section className="card">
        <h2>مكتب الانتخابات</h2>
        <span className="mu">{l.data?.internal ?? "سجل داخلي للفريق."}</span>
        {s && (s.election_day ? <div className={`msg ${s.in_silence ? "warn" : ""}`}>{s.name}: يوم الاقتراع {s.election_day_ar}{s.days_left != null && s.days_left >= 0 ? ` (بعد ${countAr(s.days_left, { ...W.day, two: "يومين" })})` : ""}{s.silence_ar ? ` · الصمت الانتخابي من ${s.silence_ar}` : ""}{s.in_silence ? " — الصمت الانتخابي سارٍ الآن." : ""}</div>
          : <span className="mu">لم يُضبط موسم انتخابي.</span>)}
        {can("verdicts.approve") && s && (
          <details><summary>اضبط الموسم الانتخابي</summary>
            <div className="two">
              <label className="fld">الاسم<input className="inp" value={s.name} onChange={(e) => setS({ ...s, name: e.target.value })} /></label>
              <DateField label="يوم الاقتراع" value={s.election_day} onChange={(v) => setS({ ...s, election_day: v })} />
              <DateField label="بداية الصمت الانتخابي" value={s.silence_from} onChange={(v) => setS({ ...s, silence_from: v })} />
            </div>
            <button className="btn sm pri" disabled={busy} onClick={() => act(() => api("/api/election/season", { method: "PUT", body: s }), "حُفظ الموسم، وأُضيفت قاعدة «انتخابات» إلى التحذير الموسمي.")}>احفظ</button>
          </details>)}
        <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
          {(can("sources.manage") || can("verdicts.approve")) && <button className="btn sm" onClick={() => act(() => api("/api/election/iec", { method: "POST" }), "الهيئة المستقلة للانتخاب في المصادر الرسمية.")}>أضف الهيئة المستقلة للانتخاب إلى المصادر</button>}
          <button className="btn sm" onClick={() => submit(async () => setWeekly((await api<{ text: string }>("/api/election/weekly")).text))}>ادّعاءات الحملات هذا الأسبوع</button>
        </div>
        {weekly && <><textarea className="inp" rows={8} readOnly value={weekly} aria-label="ادّعاءات الحملات هذا الأسبوع" />
          <span className="mu" style={{ fontSize: 12 }}>الحقيقة أولًا، دون عدّ للأحكام لكل مرشح. يراجعها المحرّر قبل النشر.</span></>}
        <Msg m={m} />
      </section>
      {can("verdicts.approve") && <CoverageBalance />}
      <section className="card" aria-label="مناظرة أو مؤتمر">
        <h2>مناظرة أو مؤتمر انتخابي</h2>
        <span className="mu">جلسة مباشرة كل شائعة تُسجَّل منها تحمل اسم المتحدث وتُربط به.</span>
        <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
          <input className="inp" style={{ flex: "1 1 200px" }} value={deb.title} onChange={(e) => setDeb({ ...deb, title: e.target.value })} placeholder="مناظرة الدائرة الثالثة" aria-label="اسم الجلسة" />
          <input className="inp" style={{ flex: "1 1 160px" }} value={deb.speaker} onChange={(e) => setDeb({ ...deb, speaker: e.target.value })} placeholder="اسم المتحدث" aria-label="المتحدث" />
          <button className="btn sm pri" disabled={busy} onClick={() => submit(async () => { try { const r = await api<{ link: string }>("/api/election/debate", { method: "POST", body: deb }); nav(r.link); } catch (x) { setM({ k: "err", t: (x as Error).message }); } })}>ابدأ الجلسة</button>
        </div>
      </section>
      <section className="card" aria-label="المتحدثون">
        <h2>المتحدثون المربوطون بشائعات</h2>
        <input className="inp" value={q} onChange={(e) => setQ(e.target.value)} placeholder="ابحث بالاسم" aria-label="ابحث بالاسم" />
        <LoadState l={l} what="المتحدثين" />
        {l.data?.speakers.map((p) => (
          <Link key={p.entity_id} to={`/election/${p.entity_id}`} className="row" style={{ textDecoration: "none" }}>
            <span className="f"><b>{p.name}</b><br /><span className="mu">{[p.role, p.district, p.list_name].filter(Boolean).join(" · ") || "دون صفة"}</span></span>
          </Link>
        ))}
        {l.data && !l.data.speakers.length && <span className="mu">لا متحدثين بعد. اربط صاحب الادّعاء من بطاقة الشائعة (المزيد ← العمل).</span>}
      </section>
    </div>
  );
}

function SpeakerView({ eid, roles }: { eid: number; roles: string[] }) {
  const l = useLoad(() => api<SpeakerPage>(`/api/speakers/${eid}`), [eid]);
  const [p, setP] = useState<SpeakerPage | null>(null);
  useEffect(() => { if (l.data) setP(l.data); }, [l.data]);
  const [m, setM] = useState<M>(null);
  const [busy, submit] = useSubmit();
  if (!p) return <LoadState l={l} what="المتحدث" />;
  return (
    <section className="card" style={PAGE} data-speaker>
      <h2>{p.name}</h2>
      <span className="msg">{p.internal}</span>
      <div className="two">
        <label className="fld">الصفة<select className="inp" value={p.role} onChange={(e) => setP({ ...p, role: e.target.value })}><option value="">—</option>{roles.map((r) => <option key={r}>{r}</option>)}</select></label>
        <label className="fld">الدائرة<input className="inp" value={p.district} onChange={(e) => setP({ ...p, district: e.target.value })} /></label>
        <label className="fld">القائمة أو الحزب<input className="inp" value={p.list_name} onChange={(e) => setP({ ...p, list_name: e.target.value })} /></label>
      </div>
      <button className="btn sm pri" style={{ alignSelf: "flex-start" }} disabled={busy} onClick={() => submit(async () => {
        try { await api(`/api/speakers/${eid}`, { method: "PUT", body: { role: p.role, district: p.district, list_name: p.list_name, note: p.note } }); setM({ k: "ok", t: "حُفظ." }); } catch (x) { setM({ k: "err", t: (x as Error).message }); }
      })}>احفظ</button>
      <Msg m={m} />
      <h3>الشائعات المنسوبة إليه</h3>
      {p.claims.map((c) => <Link key={c.id} to={c.link} className="row" style={{ textDecoration: "none" }}><span className="f">{c.text}<br /><span className="mu">{c.date}</span></span>{c.verdict && <span className="pill p-n">{c.verdict}</span>}</Link>)}
      <Link to="/election">مكتب الانتخابات</Link>
    </section>
  );
}

// ---------- من الميدان ----------

const store = idbStore();

/** المتصفح يسمح بالموقع في هذه الصفحة؟ سياسة الصلاحيات تتبع الصفحة التي فُتحت أولًا، فإن فُتح البرنامج من الرئيسية
 * ثم انتقل إلى هنا فالموقع مغلق: نعيد فتح /field نفسها مرة واحدة (K4). */
function geoAllowedByPolicy(): boolean | null {
  const d = document as Document & { featurePolicy?: { allowsFeature: (f: string) => boolean }; permissionsPolicy?: { allowsFeature: (f: string) => boolean } };
  const pol = d.permissionsPolicy ?? d.featurePolicy;
  return pol ? pol.allowsFeature("geolocation") : null;
}

const fieldHttp = {
  json: <T,>(path: string, method: string, body?: unknown) => api<T>(path, { method, body }),
  form: <T,>(path: string, f: FormData) => apiForm<T>(path, f),
  put: async (path: string, offset: number, chunk: Blob) => {
    let r: Response;
    try {
      r = await fetch(path, { method: "PUT", credentials: "same-origin", body: chunk,
        headers: { "X-Marsad": "1", "X-Offset": String(offset), "Content-Type": "application/octet-stream" } });
    } catch { netStatus(false); throw new ApiError(0, "تعذّر الاتصال بالخادم"); }
    const d = await r.json().catch(() => null);
    if (!r.ok) throw new ApiError(r.status, typeof d?.detail === "string" ? d.detail : "تعذّر رفع جزء من الملف");
    return d as { received: number };
  },
};

export function Field() {
  const can = useCan();
  const [claim, setClaim] = useState<PickedClaim | null>(null);
  const [caseId, setCaseId] = useState("");
  const [useLoc, setUseLoc] = useState(false);
  const [note, setNote] = useState("");
  const [queue, setQueue] = useState<FieldItem[]>([]);
  const [m, setM] = useState<M>(null);
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState<Record<string, number>>({});
  const [hashing, setHashing] = useState<number | null>(null);
  const [persisted, setPersisted] = useState<boolean | null>(null);
  const refresh = () => store.all().then(setQueue).catch(() => setQueue([]));
  useEffect(() => {
    if (geoAllowedByPolicy() === false && !sessionStorage.getItem("marsad.field-reopened")) {
      sessionStorage.setItem("marsad.field-reopened", "1");
      location.replace("/field");  // تُفتح الصفحة نفسها فتحًا كاملًا فيُسمح بالموقع فيها وحدها
    }
  }, []);
  const send = async () => {
    setBusy(true);
    try {
      const r = await flush(store, (x) => x.blob.size > CHUNKED_ABOVE
        ? chunkedUpload(x, fieldHttp, store.put, (sent, total) => setProgress((p) => ({ ...p, [x.id]: Math.round((sent / total) * 100) })))
        : apiForm<{ sealed: boolean; duplicate: boolean }>("/api/field/capture", formOf(x)));
      if (r.sent) setM({ k: "ok", t: `رُفعت ${countAr(r.sent, SHOT)}. ما لم يتغير في الطريق: ${r.sealed} من ${r.sent}.` });
      else if (r.left) setM({ k: "warn", t: "لا اتصال الآن: اللقطات محفوظة على هاتفك، وتُرفع وحدها حين يعود الاتصال." });
    } finally { setBusy(false); await refresh(); }
  };
  useEffect(() => { void refresh().then(() => send()); const on = () => void send(); addEventListener("online", on); return () => removeEventListener("online", on); }, []);
  const take = async (f: File | undefined) => {
    if (!f) return;
    setM(null);
    if (!claim && !caseId) { setM({ k: "err", t: "اختر الشائعة أو اكتب رقم التحقيق أولًا." }); return; }
    if (f.size > 100 * 1024 * 1024 && saveData()
        && !(await askConfirm({ title: "ملف كبير على اتصال محدود", message: `حجم الملف ${sizeAr(f.size)}. رفعه يستهلك من باقتك. يبقى على هاتفك ويُرفع على أجزاء، ويمكنك قصّه أولًا.`, ok: "احفظه وارفعه" }))) return;
    setHashing(0);
    const sha = await sha256File(f, (p) => setHashing(Math.round(p * 100))).finally(() => setHashing(null));  // قطعًا: فيديو كبير لا يملأ ذاكرة الهاتف
    let loc: FieldItem["loc"] = null;
    if (useLoc && "geolocation" in navigator) {
      loc = await new Promise((res) => navigator.geolocation.getCurrentPosition(
        (p) => res({ lat: p.coords.latitude, lon: p.coords.longitude, accuracy: p.coords.accuracy }), () => res(null), { enableHighAccuracy: true, timeout: 15000 }));
      if (!loc) setM({ k: "warn", t: "لم نحصل على الموقع (رُفض الإذن أو لا إشارة). ستُحفظ اللقطة دون موقع." });
    }
    const item: FieldItem = { id: newId(), name: f.name || "field.jpg", type: f.type, blob: f, sha, captured_at: new Date().toISOString(),
      target: claim ? { claim_id: claim.id, label: claim.text } : { case_id: Number(caseId), label: `تحقيق ${caseId}` }, loc, note, tries: 0 };
    await store.put(item);
    if (persisted === null && navigator.storage?.persist) {
      // تخزين دائم: المتصفح لا يمسح اللقطات المنتظرة حين تضيق مساحة الهاتف
      setPersisted(await navigator.storage.persist().catch(() => false));
    }
    setUseLoc(false);
    setNote("");
    await refresh();
    await send();
  };
  return (
    <section className="card" style={PAGE} aria-labelledby="fd-h" data-field>
      <h2 id="fd-h">التقط من الميدان</h2>
      <span className="mu">صوّر في مكان الحدث. تُحسب بصمة الملف على هاتفك قبل أن يغادره، ويتأكد الخادم أنها هي نفسها حين يصل («مختومة ببصمتها»). دون اتصال تبقى اللقطة على هاتفك وتُرفع حين يعود.</span>
      {can("claims.create") && <ClaimPicker value={claim} onChange={setClaim} label="أرفقها بالشائعة" />}
      {can("cases.create") && !claim && <label className="fld" style={{ maxWidth: 220 }}>أو رقم التحقيق<input className="inp" dir="ltr" inputMode="numeric" value={caseId} onChange={(e) => setCaseId(e.target.value.replace(/\D/g, ""))} /></label>}
      <label className="fld">ملاحظة (اختيارية)<input className="inp" value={note} onChange={(e) => setNote(e.target.value)} placeholder="ما الذي تراه؟ أين أنت بالضبط؟" /></label>
      <label className="row" style={{ gap: 6, flexDirection: "row", alignItems: "center" }}><input type="checkbox" checked={useLoc} onChange={(e) => setUseLoc(e.target.checked)} />
        أضف موقعي الآن (يسألك الهاتف عن الإذن، لهذه اللقطة فقط)</label>
      <label className="btn pri" style={{ alignSelf: "flex-start" }}>📷 التقط صورة أو فيديو
        <input type="file" accept="image/*,video/*" capture="environment" hidden onChange={(e) => { void take(e.target.files?.[0]); e.target.value = ""; }} aria-label="التقط صورة أو فيديو" /></label>
      <Msg m={m} />
      {hashing !== null && <div className="msg" role="status">تُحسب بصمة الملف على هاتفك… {hashing}%</div>}
      {queue.length > 0 && <div className="msg warn" data-field-queue>{countAr(queue.length, SHOT)} على هاتفك تنتظر الرفع.
        <button className="btn sm" disabled={busy} onClick={() => void send()} style={{ marginInlineStart: 8 }}>أعد المحاولة الآن</button>
        {queue.map((x) => <div key={x.id} className="mu" data-field-item>{x.name} · {sizeAr(x.blob.size)}
          {progress[x.id] != null ? ` · رُفع ${progress[x.id]}%` : x.sent ? ` · رُفع ${Math.round((x.sent / x.blob.size) * 100)}% (يُكمل من هناك)` : ""}
          {x.error ? `: ${x.error}` : ""}</div>)}</div>}
      {persisted === false && <span className="mu" style={{ fontSize: 12 }}>المتصفح لم يمنح تخزينًا دائمًا: إن ضاقت مساحة الهاتف قد يمسح اللقطات المنتظرة. ارفعها حين يعود الاتصال، أو ثبّت البرنامج على الشاشة الرئيسية.</span>}
      <span className="mu" style={{ fontSize: 12 }}>النسخة التي تُنشر للجمهور تُنزَّل من مختبر الصور «دون بيانات الموقع».</span>
    </section>
  );
}

// ---------- سجل المخاطر القانونية وحق الرد ----------

type Risk = { id: number; claim_id: number | null; kind_ar: string; title: string; received: string; review_ar: string; hold: boolean; status: string; created: string };

export function LegalRegister() {
  const l = useLoad(() => api<{ risks: Risk[]; disclaimer: string }>("/api/legal"), []);
  const r = useLoad(() => api<{ claims: { id: number; text: string; speaker: string; label: string; link: string }[] }>("/api/desk/reply-pending"), []);
  return (
    <div style={PAGE} data-legal-register>
      <section className="card">
        <h2>سجل المخاطر القانونية</h2>
        <span className="mu">{l.data?.disclaimer ?? ""} الإنذارات والشكاوى المفتوحة على الشائعات، وما عليه «حفظ قانوني» (لا يُمحى شيء منه في مدد الاحتفاظ).</span>
        <LoadState l={l} what="السجل" />
        {l.data?.risks.map((x) => (
          <Link key={x.id} to={`/claims/${x.claim_id}`} className="row" style={{ textDecoration: "none" }}>
            <span className="f"><b>{x.title}</b><br /><span className="mu">{x.kind_ar} · {x.received || x.created} · مراجعة المحامي: {x.review_ar}</span></span>
            {x.hold && <span className="pill p-ac">حفظ قانوني</span>}
          </Link>
        ))}
        {l.data && !l.data.risks.length && <span className="mu">لا مخاطر مفتوحة.</span>}
      </section>
      <section className="card" aria-label="حق الرد">
        <h2>حق الرد: تواصل لم يُسجَّل</h2>
        <span className="mu">شائعات حكمها «خطأ» أو «مفبرك» أو «مضلل» وصاحبها معروف بالاسم، ولم يُسجَّل تواصل معه.</span>
        <LoadState l={r} what="القائمة" />
        {r.data?.claims.map((c) => <Link key={c.id} to={c.link} className="row" style={{ textDecoration: "none" }}><span className="f">{c.text}<br /><span className="mu">{c.speaker} · {c.label}</span></span></Link>)}
        {r.data && !r.data.claims.length && <span className="mu">لا شيء ينتظر.</span>}
      </section>
    </div>
  );
}

const CRISIS_KINDS: Record<string, string> = { disaster: "كارثة", war: "حرب أو نزاع", storm: "عاصفة أو منخفض", quake: "زلزال",
  attack: "هجوم أو حادث أمني", other: "حدث آخر" };
type Sug = { kind: string; ref_id: number; title: string; link: string; why: string[] };

/** «يجمع الحدث وحده» (r5 #7): كلمات وأماكن ونافذة زمنية؛ ما يطابقها من شائعات وأخبار وبلاغات يُقترح، ويُضاف بضغطة. لا يُضاف شيء وحده. */
function CrisisRules({ id, e, busy, put, onAdded }: { id: number; e: Event; busy: boolean; put: (body: object, ok?: string) => void; onAdded: (e: Event) => void }) {
  const [kw, setKw] = useState((e.rules?.keywords ?? []).join("، "));
  const [pl, setPl] = useState((e.rules?.places ?? []).join("، "));
  const [sug, setSug] = useState<{ claim: Sug[]; item: Sug[]; tip: Sug[] } | null>(null);
  const [err, setErr] = useState("");
  const load = () => api<{ claim: Sug[]; item: Sug[]; tip: Sug[] }>(`/api/crisis/${id}/suggestions`).then(setSug).catch(() => setSug(null));
  useEffect(() => { void load(); }, [id, e.rules?.keywords?.join(","), e.rules?.places?.join(",")]);  // eslint-disable-line react-hooks/exhaustive-deps
  const add = async (s: Sug) => {
    setErr("");
    try { onAdded(await api<Event>(`/api/crisis/${id}/links`, { method: "POST", body: { kind: s.kind, ref_id: s.ref_id } })); void load(); }
    catch (x) { setErr((x as Error).message); }
  };
  const all = sug ? [...sug.claim, ...sug.item, ...sug.tip] : [];
  const kindAr: Record<string, string> = { claim: "شائعة", item: "خبر", tip: "بلاغ" };
  return (
    <section className="card" aria-label="الجمع التلقائي" data-crisis-rules>
      <h2>ما يطابق الحدث</h2>
      <span className="mu">اكتب كلمات الحدث وأماكنه (بفاصلة). ما يُسجَّل أو يُرصد بعد فتح الحدث ويطابقها يظهر هنا اقتراحًا، تضيفه بضغطة. لا يُضاف شيء وحده.</span>
      <div className="two">
        <label className="fld">كلمات الحدث<input className="inp" value={kw} onChange={(x) => setKw(x.target.value)} placeholder="جسر عبدون، انهيار" aria-label="كلمات الحدث" /></label>
        <label className="fld">الأماكن (اختياري، شرط إضافي)<input className="inp" value={pl} onChange={(x) => setPl(x.target.value)} placeholder="عمّان" aria-label="أماكن الحدث" /></label>
      </div>
      <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} disabled={busy}
        onClick={() => put({ rules: { keywords: kw, places: pl, since: e.rules?.since ?? "" } }, "حُفظت كلمات الحدث.")} data-crisis-rules-save>احفظ الكلمات</button>
      {err && <div className="msg err" role="alert">{err}</div>}
      {sug && !all.length && (e.rules?.keywords?.length ?? 0) > 0 && <span className="mu">لا جديد يطابق الكلمات الآن.</span>}
      {all.map((s) => (
        <div key={`${s.kind}-${s.ref_id}`} className="row" data-crisis-suggestion>
          <span className="f"><span className="pill p-n">{kindAr[s.kind]}</span> <Link to={s.link}>{s.title}</Link><br /><span className="mu">يطابق: {s.why.join("، ")}</span></span>
          <button type="button" className="btn sm" onClick={() => add(s)}>أضفه إلى الحدث</button>
        </div>))}
    </section>
  );
}

type Bal = { rows: { group: string; registered: number; checked: number; share: number }[]; total: number; note: string; warning: string; season: string };

/** «توازن التغطية» (r5 #11): للمحرّر وحده، للمراجعة الذاتية. عدد ما سُجّل وما حُسم لكل قائمة أو حزب، دون أحكام ولا أسماء أشخاص. لا يُنشر ولا يُصدَّر. */
function CoverageBalance() {
  const [b, setB] = useState<Bal | null>(null);
  useEffect(() => { api<Bal>("/api/election/balance").then(setB).catch(() => setB(null)); }, []);
  if (!b) return null;
  return (
    <section className="card" aria-label="توازن التغطية" data-coverage-balance>
      <h2>توازن التغطية</h2>
      <span className="mu">{b.note}</span>
      {b.warning && <div className="msg warn" role="status">{b.warning}</div>}
      {!b.rows.length ? <span className="mu">لا شائعات مربوطة بمتحدثين بعد في هذا الموسم.</span> : <div className="tw"><table>
        <thead><tr><th>القائمة أو الحزب</th><th>سُجّلت</th><th>حُسمت</th><th>النسبة من المسجّل</th></tr></thead>
        <tbody>{b.rows.map((r) => <tr key={r.group}><td>{r.group}</td><td>{r.registered}</td><td>{r.checked}</td><td>{r.share}٪</td></tr>)}</tbody>
      </table></div>}
    </section>
  );
}
