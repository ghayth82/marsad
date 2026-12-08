// نشرة الإشاعات الأسبوعية: مسودة تلقائية أو بضغطة، يحررها الفريق ويعتمدها المحرر، وتُصدَّر Word وPDF ونصًا.
import { Fragment, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, ApiError } from "../../api";
import { ExportMenu } from "../../components/ExportMenu";
import { fmtDateAr, fmtDateTimeAr } from "../../lib/i18n";
import { LoadState, useLoad, useSubmit } from "../../ui/LoadState";
import { applyFormat, blocks, boldParts } from "./format";

type Section = { key: string; title: string; body: string };
type Row = { id: number; title: string; status: "draft" | "approved"; auto: boolean; period_start: string; period_end: string;
  created_at: string; approved_at: string | null; updated_at: string | null };
type Full = Row & { sections: Section[]; approved_by: string; updated_by: string };
type ListT = { bulletins: Row[]; schedule: { enabled: boolean; weekday: number; time: string }; days: string[]; public: boolean;
  can_edit: boolean; can_approve: boolean; can_manage: boolean };
type Msg = { k: string; t: string } | null;

const lastDay = (iso: string) => new Date(new Date(iso).getTime() - 1000);

export function Rich({ text }: { text: string }) {
  return <>{boldParts(text).map((p, i) => (p.bold ? <b key={i}>{p.text}</b> : <Fragment key={i}>{p.text}</Fragment>))}</>;
}

export function Preview({ sections }: { sections: Section[] }) {
  return (
    <div className="ob-preview">
      {sections.map((s, i) => (
        <section key={i}>
          <h3>{s.title}</h3>
          {blocks(s.body).map((b, k) => b.kind === "list"
            ? <ul key={k}>{b.items.map((x, j) => <li key={j}><Rich text={x} /></li>)}</ul>
            : <p key={k}><Rich text={b.text} /></p>)}
        </section>
      ))}
    </div>
  );
}

export function BulletinPage() {
  const { id } = useParams();
  const nav = useNavigate();
  const l = useLoad(() => api<ListT>("/api/observatory/bulletins"), [], { keep: true });
  const [msg, setMsg] = useState<Msg>(null);
  const [busy, submit] = useSubmit();
  const d = l.data;
  useEffect(() => {
    if (d && !id && d.bulletins.length) nav(`/observatory/bulletin/${d.bulletins[0].id}`, { replace: true });
  }, [d, id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <LoadState l={l} what="النشرات" />;
  const create = () => submit(async () => {
    setMsg(null);
    try {
      const b = await api<Full>("/api/observatory/bulletins", { method: "POST", body: {} });
      await l.reload();
      nav(`/observatory/bulletin/${b.id}`);
      setMsg({ k: "ok", t: "أُنشئت مسودة من الأيام السبعة الماضية. راجعها وعدّلها قبل الاعتماد." });
    } catch (e) { setMsg({ k: "err", t: (e as Error).message }); }
  });
  return (
    <div className="cols">
      <div className="side">
        <section className="card" aria-labelledby="bl-h">
          <h2 id="bl-h">النشرات</h2>
          <span className="mu">مسودة كل أسبوع بأحكامه المعتمدة والأكثر انتشارًا وما عاد. لا تُنشر إلا بعد أن يعتمدها المحرر، ولا تقييم مواقع فيها.</span>
          {d.can_edit && <button className="btn pri" onClick={create} disabled={busy}>{busy ? "يُنشئ…" : "أنشئ الآن"}</button>}
          {msg && <div className={`msg ${msg.k}`} role="status">{msg.t}</div>}
          {!d.bulletins.length && <span className="mu">لا نشرات بعد. تُنشأ المسودة تلقائيًا في موعدها، أو اضغط «أنشئ الآن».</span>}
          <ul className="ob-list">
            {d.bulletins.map((b) => (
              <li key={b.id}>
                <Link to={`/observatory/bulletin/${b.id}`} className={String(b.id) === id ? "on" : ""} aria-current={String(b.id) === id ? "page" : undefined}>
                  <span>{b.title}</span>
                  <span className="mu">{fmtDateAr(b.period_start)} – {fmtDateAr(lastDay(b.period_end))}{b.auto ? " · تلقائية" : ""}</span>
                </Link>
                <span className={`pill ${b.status === "approved" ? "p-ok" : "p-warn"}`}>{b.status === "approved" ? "معتمدة" : "مسودة"}</span>
              </li>
            ))}
          </ul>
        </section>
        <ScheduleCard d={d} onDone={l.reload} />
      </div>
      <div className="grow">
        {id ? <Editor key={id} id={Number(id)} canEdit={d.can_edit} canApprove={d.can_approve} onChanged={l.reload} /> : null}
      </div>
    </div>
  );
}

function ScheduleCard({ d, onDone }: { d: ListT; onDone: () => void }) {
  const [sc, setSc] = useState(d.schedule);
  const [msg, setMsg] = useState<Msg>(null);
  const [busy, submit] = useSubmit();
  const save = (body: object, url: string, ok: string) => submit(async () => {
    setMsg(null);
    try { await api(url, { method: "PUT", body }); setMsg({ k: "ok", t: ok }); onDone(); } catch (e) { setMsg({ k: "err", t: (e as Error).message }); }
  });
  return (
    <section className="card" aria-labelledby="bl-sc">
      <h2 id="bl-sc">موعد المسودة التلقائية</h2>
      {d.can_approve ? (
        <form style={{ display: "flex", flexDirection: "column", gap: 8 }} onSubmit={(e) => { e.preventDefault(); save(sc, "/api/observatory/bulletins-schedule", "حُفظ الموعد."); }}>
          <label className="chk"><input type="checkbox" checked={sc.enabled} onChange={(e) => setSc({ ...sc, enabled: e.target.checked })} />أنشئ مسودة كل أسبوع تلقائيًا</label>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <label className="fld" style={{ flex: "1 1 120px" }}>اليوم
              <select className="inp" value={sc.weekday} disabled={!sc.enabled} onChange={(e) => setSc({ ...sc, weekday: Number(e.target.value) })}>
                {d.days.map((n, i) => <option key={i} value={i}>{n}</option>)}</select></label>
            <label className="fld" style={{ flex: "1 1 100px" }}>الساعة
              <input className="inp" type="time" value={sc.time} disabled={!sc.enabled} onChange={(e) => setSc({ ...sc, time: e.target.value })} /></label>
          </div>
          <button className="btn sm" disabled={busy}>حفظ الموعد</button>
        </form>
      ) : <span className="mu">{d.schedule.enabled ? `كل ${d.days[d.schedule.weekday]} الساعة ${d.schedule.time}.` : "متوقفة؛ يفعّلها المحرر."}</span>}
      <span className="mu">المسودة تغطي الأيام السبعة السابقة للموعد، وتصل تنبيهًا للفريق. لا يُنشر شيء تلقائيًا.</span>
      {d.can_manage && (
        <label className="chk"><input type="checkbox" checked={d.public} disabled={busy}
          onChange={(e) => save({ public: e.target.checked }, "/api/observatory/bulletins-public", e.target.checked ? "فُعّلت الصفحة العامة." : "أُوقفت الصفحة العامة.")} />
          صفحة عامة للنشرات المعتمدة فقط (<a href="/public/bulletins" target="_blank" rel="noreferrer"><bdi dir="ltr">/public/bulletins</bdi></a>)</label>
      )}
      {msg && <div className={`msg ${msg.k}`} role="status">{msg.t}</div>}
    </section>
  );
}

function Editor({ id, canEdit, canApprove, onChanged }: { id: number; canEdit: boolean; canApprove: boolean; onChanged: () => void }) {
  const l = useLoad(() => api<Full>(`/api/observatory/bulletins/${id}`), [id], { notFound: true });
  const [title, setTitle] = useState("");
  const [secs, setSecs] = useState<Section[]>([]);
  const [dirty, setDirty] = useState(false);
  const [preview, setPreview] = useState(false);
  const [msg, setMsg] = useState<Msg>(null);
  const [busy, submit] = useSubmit();
  const areas = useRef<(HTMLTextAreaElement | null)[]>([]);
  const b = l.data;
  useEffect(() => { if (b) { setTitle(b.title); setSecs(b.sections); setDirty(false); } }, [b]);
  if (l.notFound) return <section className="card"><span className="mu">هذه النشرة غير موجودة (ربما حُذفت).</span></section>;
  if (!b) return <LoadState l={l} what="النشرة" />;
  const set = (i: number, patch: Partial<Section>) => { setSecs(secs.map((s, k) => (k === i ? { ...s, ...patch } : s))); setDirty(true); };
  const move = (i: number, dir: -1 | 1) => {
    const j = i + dir;
    if (j < 0 || j >= secs.length) return;
    const n = [...secs]; [n[i], n[j]] = [n[j], n[i]]; setSecs(n); setDirty(true);
  };
  const fmt = (i: number, kind: "bold" | "bullet") => {
    const ta = areas.current[i];
    if (!ta) return;
    const r = applyFormat(secs[i].body, ta.selectionStart, ta.selectionEnd, kind);
    set(i, { body: r.text });
    requestAnimationFrame(() => { ta.focus(); ta.setSelectionRange(r.caret, r.caret); });
  };
  const save = () => submit(async () => {
    setMsg(null);
    try {
      const r = await api<Full>(`/api/observatory/bulletins/${id}`, { method: "PUT", body: { title, sections: secs, base_updated_at: b.updated_at ?? "" } });
      l.setData(r); setDirty(false); onChanged();
      setMsg({ k: "ok", t: b.status === "approved" ? "حُفظ. صارت مسودة من جديد وتحتاج اعتماد المحرر." : "حُفظ." });
    } catch (e) {
      setMsg({ k: "err", t: (e as Error).message });
      if (e instanceof ApiError && e.status === 409) l.reload();
    }
  });
  const approve = (ok: boolean) => submit(async () => {
    setMsg(null);
    try { const r = await api<Full>(`/api/observatory/bulletins/${id}/approve`, { method: "POST", body: { approve: ok } }); l.setData(r); onChanged();
      setMsg({ k: "ok", t: ok ? "اعتُمدت النشرة. صدّرها أو انسخ نصها للنشر." : "أُعيدت مسودة." }); }
    catch (e) { setMsg({ k: "err", t: (e as Error).message }); }
  });
  const approved = b.status === "approved";
  return (
    <section className="card" aria-label="تحرير النشرة">
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <span className={`pill ${approved ? "p-ok" : "p-warn"}`}>{approved ? "معتمدة" : "مسودة"}</span>
        <span className="mu" style={{ flex: 1 }}>{fmtDateAr(b.period_start)} – {fmtDateAr(lastDay(b.period_end))}</span>
        <div className="seg" role="group" aria-label="العرض">
          <button className={!preview ? "on" : ""} onClick={() => setPreview(false)}>تحرير</button>
          <button className={preview ? "on" : ""} onClick={() => setPreview(true)}>معاينة</button>
        </div>
        <ExportMenu href={`/api/observatory/bulletins/${id}/export`} title="تصدير النشرة" formats={["docx", "print", "text"]} />
      </div>
      {approved ? <div className="msg ok">اعتمدها {b.approved_by || "المحرر"} في {fmtDateTimeAr(b.approved_at)}. أي تعديل يعيدها مسودة.</div>
        : <div className="msg warn">مسودة: لا تُنشر قبل أن يعتمدها المحرر.{dirty ? " لديك تعديلات لم تُحفظ." : ""}</div>}
      {preview ? (<><h2>{title}</h2><Preview sections={secs} /></>) : (
        <>
          <label className="fld">عنوان النشرة<input className="inp" value={title} disabled={!canEdit} onChange={(e) => { setTitle(e.target.value); setDirty(true); }} /></label>
          {secs.map((s, i) => (
            <fieldset key={i} className="ob-sec">
              <legend className="sr-only">القسم {i + 1}</legend>
              <div style={{ display: "flex", gap: 6, alignItems: "flex-end", flexWrap: "wrap" }}>
                <label className="fld" style={{ flex: "1 1 200px" }}>عنوان القسم {i + 1}
                  <input className="inp" value={s.title} disabled={!canEdit} onChange={(e) => set(i, { title: e.target.value })} /></label>
                {canEdit && <>
                  <button type="button" className="btn sm" onClick={() => fmt(i, "bullet")} aria-label={`بند قائمة في القسم ${i + 1}`}>• بند</button>
                  <button type="button" className="btn sm" onClick={() => fmt(i, "bold")} aria-label={`نص عريض في القسم ${i + 1}`}><b>ع</b> عريض</button>
                  <button type="button" className="btn sm" onClick={() => move(i, -1)} disabled={i === 0} aria-label={`انقل القسم ${i + 1} إلى الأعلى`}>↑</button>
                  <button type="button" className="btn sm" onClick={() => move(i, 1)} disabled={i === secs.length - 1} aria-label={`انقل القسم ${i + 1} إلى الأسفل`}>↓</button>
                  <button type="button" className="btn sm danger" onClick={() => { setSecs(secs.filter((_, k) => k !== i)); setDirty(true); }} disabled={secs.length <= 1}
                    aria-label={`احذف القسم ${i + 1}`}>حذف</button>
                </>}
              </div>
              <textarea ref={(el) => { areas.current[i] = el; }} className="inp" rows={Math.min(14, Math.max(3, s.body.split("\n").length + 1))}
                value={s.body} disabled={!canEdit} onChange={(e) => set(i, { body: e.target.value })} aria-label={`نص القسم: ${s.title}`}
                style={{ height: "auto", padding: 10 }} />
            </fieldset>
          ))}
          {canEdit && <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} onClick={() => { setSecs([...secs, { key: `s${Date.now()}`, title: "قسم جديد", body: "" }]); setDirty(true); }}>إضافة قسم</button>}
          <span className="mu">السطر الذي يبدأ بـ «- » بند قائمة، و**النص بين نجمتين** عريض.</span>
        </>
      )}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        {canEdit && <button className="btn pri" onClick={save} disabled={busy || !dirty}>{busy ? "يحفظ…" : "حفظ التعديلات"}</button>}
        {canApprove && !approved && <button className="btn" onClick={() => approve(true)} disabled={busy || dirty} title={dirty ? "احفظ التعديلات أولًا" : undefined}>اعتماد النشرة</button>}
        {canApprove && approved && <button className="btn" onClick={() => approve(false)} disabled={busy}>إعادتها مسودة</button>}
      </div>
      {!canApprove && !approved && <span className="mu">الاعتماد للمحرر. احفظ تعديلاتك وسيراها.</span>}
      {msg && <div className={`msg ${msg.k}`} role="status">{msg.t}</div>}
    </section>
  );
}
