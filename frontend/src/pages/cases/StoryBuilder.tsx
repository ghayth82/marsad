// الشاشة 11: بناء القصة.
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../../api";
import { LoadState, NotFound, isNotFound, useLoad } from "../../ui/LoadState";
import { Presence } from "../../components/Presence";
import { PrepublishPanel, gatedDownload } from "../../components/Prepublish";
import { useCan } from "../../session";
import "../../styles/evidence.css";

type Draft = { id: number; case_id: number; case_title: string; title: string; status: string; version: number; angle?: string; body?: string; questions?: string[];
  check: { sentences: { text: string; sourced: boolean; needs_source: boolean }[]; unsourced: string[]; broken_refs: string[]; all_sourced: boolean };
  checklist: { key: string; label: string; mode: string; done: boolean }[]; ready: boolean; sources: { doc: number; filename: string; sha256: string; method: string }[] };

export function StoryBuilder() {
  const { id } = useParams();
  if (id && !/^\d+$/.test(id)) return <NotFound what="المسودة" back="/story-builder" backLabel="كل المسودات" />;
  return id ? <Builder id={Number(id)} /> : <DraftList />;
}

function DraftList() {
  const l = useLoad(() => api<{ id: number; title: string; status: string; case_id: number; case_title: string; updated_at: string }[]>("/api/drafts"), []);
  const rows = l.data ?? [];
  return (
    <section className="card">
      <h2>المسودات</h2>
      <LoadState l={l} what="المسودات" />
      {l.data && !rows.length && <div className="empty"><span>لا مسودات بعد. المسودة تبدأ من تحقيق: افتح تحقيقًا ثم اضغط «ابنِ القصة من الأدلة».</span><Link className="btn pri" to="/cases">افتح التحقيقات</Link></div>}
      {rows.map((d) => (
        <div key={d.id} className="row"><span className="f"><Link to={`/story-builder/${d.id}`}><b>{d.title}</b></Link><br /><span className="mu" style={{ fontSize: 12 }}>تحقيق #{d.case_id}: {d.case_title}</span></span>
          <span className={`pill ${d.status === "approved" ? "p-ok" : "p-n"}`}>{d.status === "approved" ? "معتمدة" : "مسودة"}</span></div>
      ))}
    </section>
  );
}

function Builder({ id }: { id: number }) {
  const can = useCan();
  const nav = useNavigate();
  const [d, setD] = useState<Draft | null>(null);
  const [f, setF] = useState({ title: "", angle: "", body: "", questions: "" });
  const [msg, setMsg] = useState<{ text: string; err?: boolean } | null>(null);
  const [dirty, setDirty] = useState(false);
  const body = useRef<HTMLTextAreaElement>(null);
  const take = (x: Draft) => { setD(x); setF({ title: x.title, angle: x.angle ?? "", body: x.body ?? "", questions: (x.questions ?? []).join("\n") }); setDirty(false); };
  const [missing, setMissing] = useState(false);
  const first = () => api<Draft>(`/api/drafts/${id}`).then((x) => { setMsg(null); take(x); }).catch((x) => { if (isNotFound(x)) setMissing(true); else setMsg({ text: (x as Error).message, err: true }); });
  useEffect(() => { setMissing(false); first(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (missing) return <NotFound what="المسودة" back="/story-builder" backLabel="كل المسودات" />;
  if (!d) return <LoadState l={{ data: null, error: msg?.err ? msg.text : null, loading: !msg, reload: first }} what="المسودة" />;
  const run = async (fn: () => Promise<Draft>, ok: string) => { setMsg(null); try { take(await fn()); setMsg({ text: ok }); } catch (x) { setMsg({ text: (x as Error).message, err: true }); } };
  const save = () => run(() => api<Draft>(`/api/drafts/${id}`, { method: "PUT", body: { title: f.title, angle: f.angle, body: f.body, questions: f.questions.split("\n").filter((q) => q.trim()), version: d.version } }), "حُفظت المسودة.");
  const editable = can("stories.write");
  return (
    <div className="cols">
      <div className="grow">
        <span className="mu"><Link to="/cases">التحقيقات</Link> › <Link to={`/cases/${d.case_id}`}>تحقيق #{d.case_id}</Link> › المسودة</span>
        <Presence path={`/story-builder/${d.id}`} editing={dirty} />
        <section className="card">
          <label className="fld">العنوان<input className="inp" value={f.title} disabled={!editable} onChange={(e) => { setF({ ...f, title: e.target.value }); setDirty(true); }} /></label>
          <label className="fld">الزاوية<input className="inp" value={f.angle} disabled={!editable} onChange={(e) => { setF({ ...f, angle: e.target.value }); setDirty(true); }} /></label>
          <label className="fld">المسودة
            <textarea ref={body} className="inp" rows={12} aria-label="نص المسودة" value={f.body} disabled={!editable} onChange={(e) => { setF({ ...f, body: e.target.value }); setDirty(true); }} style={{ lineHeight: 1.9 }} />
          </label>
          {editable && <CitePicker caseId={d.case_id} insert={(t) => {
            const el = body.current; const at = el ? el.selectionStart ?? f.body.length : f.body.length; const end = el ? el.selectionEnd ?? at : at;
            const next = f.body.slice(0, at) + t + f.body.slice(end);
            setF({ ...f, body: next }); setDirty(true);
            requestAnimationFrame(() => { if (el) { el.focus(); el.setSelectionRange(at + t.length, at + t.length); } });
          }} />}
          <span className="mu" style={{ fontSize: 12 }}>اربط كل معلومة بدليلها: [وثيقة 3] أو [وثيقة 3 ص 2]، أو [مادة 120] لخبر مرصود، أو [دليل 7] لدليل في بطاقة ادّعاء. ضع المؤشر حيث تريد ثم اختر من «إدراج مصدر».</span>
          <label className="fld">أسئلة مفتوحة (سطر لكل سؤال)<textarea className="inp" rows={3} value={f.questions} disabled={!editable} onChange={(e) => { setF({ ...f, questions: e.target.value }); setDirty(true); }} /></label>
          <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
            {editable && <button className="btn pri" disabled={!dirty} onClick={save}>حفظ وفحص المصادر</button>}
            <a className="btn" href={`/api/drafts/${id}/export.docx`} onClick={gatedDownload("draft", id, `/api/drafts/${id}/export.docx`, (t) => setMsg({ text: t, err: true }))}>تصدير Word</a>
            {msg && <div className={`msg ${msg.err ? "err" : ""}`} role="status" style={{ margin: 0 }}>{msg.text}{msg.err && msg.text.includes("زميل") && <button className="btn sm" onClick={() => api<Draft>(`/api/drafts/${id}`).then(take)}>حمّل الأحدث</button>}</div>}
          </div>
        </section>
        <section className="card" aria-label="المسودة مع المصادر">
          <h2>المسودة كما تُقرأ</h2>
          <span className="mu" style={{ fontSize: 12 }}>كل جملة فيها معلومة مرتبطة بدليلها. الجملة بلا دليل تظهر بخط تحتها.</span>
          <p style={{ lineHeight: 2 }}>
            {d.check.sentences.map((s, i) => (
              <span key={i} data-unsourced={!s.sourced || undefined} style={!s.sourced ? { textDecoration: "underline wavy var(--bad)", textUnderlineOffset: 5 } : undefined}>{s.text} </span>
            ))}
          </p>
          {d.check.broken_refs.length > 0 && <div className="msg err">إحالات إلى أدلة غير موجودة: {d.check.broken_refs.join("، ")}</div>}
        </section>
      </div>
      <div className="side">
        <section className="card" aria-label="المصادر">
          <h2>المصادر بجانب النص</h2>
          {!d.sources.length && <span className="mu">لا إحالات إلى وثائق بعد.</span>}
          {d.sources.map((s) => (
            <div key={s.doc} className="row"><span className="f"><Link to={`/cases/${d.case_id}/docs/${s.doc}`}>وثيقة {s.doc} · {s.filename}</Link><br /><span className="mu" dir="ltr" style={{ fontSize: 11 }}>{s.sha256.slice(0, 16)}…</span></span><span className="pill p-ok">مؤكد</span></div>
          ))}
        </section>
        <section className="card" aria-label="قبل النشر">
          <h2>قبل النشر</h2>
          {d.checklist.map((c) => (
            <label key={c.key} className="row" style={{ cursor: c.mode === "manual" && editable ? "pointer" : "default" }}>
              <input type="checkbox" checked={c.done} disabled={c.mode !== "manual" || !editable}
                     onChange={(e) => run(() => api<Draft>(`/api/drafts/${id}/checklist`, { method: "POST", body: { key: c.key, done: e.target.checked } }), "حُدّثت القائمة.")} />
              <span className="f">{c.label}{c.mode === "auto" ? " (يُحسب تلقائيًا)" : c.mode === "approve" ? " (محرّر آخر)" : ""}</span>
            </label>
          ))}
          {can("stories.approve") && d.status !== "approved" && <button className="btn pri" onClick={() => run(() => api<Draft>(`/api/drafts/${id}/approve`, { method: "POST" }), "اعتُمدت المسودة.")}>اعتماد</button>}
          {d.status === "approved" && <span className="pill p-ok">معتمدة · الإصدار {d.version}</span>}
          <button className="btn sm" onClick={() => nav(`/cases/${d.case_id}`)}>العودة إلى التحقيق</button>
        </section>
        <PrepublishPanel kind="draft" id={id} title="قائمة التذكير قبل التصدير" />
      </div>
    </div>
  );
}

type Overview = { documents: { number: number; filename: string; pages: number }[] };

/** «إدراج مصدر»: يضع الإحالة حيث المؤشر في المسودة، أو جملة مُسندة من الحقائق المؤكدة. */
function CitePicker({ caseId, insert }: { caseId: number; insert: (t: string) => void }) {
  const [docs, setDocs] = useState<Overview["documents"]>([]);
  const [facts, setFacts] = useState<string[]>([]);
  const [doc, setDoc] = useState("");
  const [page, setPage] = useState("");
  useEffect(() => {
    api<Overview>(`/api/cases/${caseId}`).then((o) => setDocs(o.documents)).catch(() => {});
    api<{ facts?: string[] }>(`/api/cases/${caseId}/skeleton`).then((k) => setFacts(k.facts ?? [])).catch(() => {});
  }, [caseId]);
  const cur = docs.find((x) => String(x.number) === doc);
  return (
    <div className="cite-pick" aria-label="إدراج مصدر">
      <select className="inp" value={doc} onChange={(e) => { setDoc(e.target.value); setPage(""); }} aria-label="الوثيقة">
        <option value="">إدراج مصدر: اختر الوثيقة…</option>
        {docs.map((x) => <option key={x.number} value={x.number}>وثيقة {x.number}: {x.filename}</option>)}
      </select>
      {cur && cur.pages > 1 && (
        <select className="inp" style={{ width: 110 }} value={page} onChange={(e) => setPage(e.target.value)} aria-label="الصفحة">
          <option value="">كل الوثيقة</option>
          {Array.from({ length: cur.pages }, (_, i) => <option key={i} value={i + 1}>ص {i + 1}</option>)}
        </select>
      )}
      <button type="button" className="btn sm" disabled={!doc} onClick={() => insert(` [وثيقة ${doc}${page ? ` ص ${page}` : ""}]`)}>إدراج مصدر</button>
      {facts.length > 0 && (
        <select className="inp" value="" onChange={(e) => { if (e.target.value) insert((e.target.value.startsWith("\n") ? "" : "\n") + e.target.value); }} aria-label="أدرج حقيقة مؤكدة">
          <option value="">أدرج حقيقة مؤكدة بمصدرها…</option>
          {facts.map((x) => <option key={x} value={x}>{x.length > 90 ? x.slice(0, 90) + "…" : x}</option>)}
        </select>
      )}
    </div>
  );
}
