// نشرة الشائعات الأسبوعية: مسودة تلقائية أو بضغطة، يحررها الفريق ويعتمدها المحرر، وتُصدَّر Word وPDF ونصًا.
// التحرير «ما تراه هو ما يُنشر» (عريض وقوائم فقط)، والنص يُخزَّن بالصيغة البسيطة نفسها (- للبند و**عريض**).
import { INTERNAL_WARNING, usePublicBase } from "../../lib/publicUrl";
import { Fragment, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, ApiError } from "../../api";
import { ExportMenu } from "../../components/ExportMenu";
import { countAr, fmtDateAr, fmtDateTimeAr, W } from "../../lib/i18n";
import { LoadState, useLoad, useSubmit } from "../../ui/LoadState";
import { blocks, boldParts, htmlToMd, mdToHtml } from "./format";

type Section = { key: string; title: string; body: string };
type Row = { id: number; title: string; status: "draft" | "approved"; auto: boolean; period_start: string; period_end: string;
  created_at: string; approved_at: string | null; updated_at: string | null };
type Flag = { section: string; section_title: string; text: string; why: string; suggestion: string; estimate?: { label: string; pct: number } | null };
type Full = Row & { sections: Section[]; approved_by: string; updated_by: string; warning?: string;
  privacy?: Flag[]; tip_channel?: string; views?: number; shares?: number; pinned?: number | null; pin_options?: Record<string, string>;
  data?: { unverified_spread?: { id: number; text: string; n: number }[]; verdicts?: number[] } };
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
  const [existing, setExisting] = useState<Row | null>(null);
  const d = l.data;
  useEffect(() => {
    if (d && !id && d.bulletins.length) nav(`/observatory/bulletin/${d.bulletins[0].id}`, { replace: true });
  }, [d, id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <LoadState l={l} what="النشرات" />;
  const create = (force = false) => submit(async () => {
    setMsg(null); setExisting(null);
    try {
      // «at»: ضغطة جديدة طلب جديد (منع التكرار يعيد رد الضغطة السابقة دقيقة كاملة)، فيظهر «توجد مسودة لهذا الأسبوع»
      const b = await api<Full>("/api/observatory/bulletins", { method: "POST", body: { force, at: Date.now() } });
      await l.reload();
      nav(`/observatory/bulletin/${b.id}`);
      setMsg({ k: "ok", t: "أُنشئت مسودة من الأيام السبعة الماضية. راجعها وعدّلها قبل الاعتماد." });
    } catch (e) {
      if (e instanceof ApiError && e.status === 409 && e.data?.existing) setExisting(e.data.existing as Row);
      else setMsg({ k: "err", t: (e as Error).message });
    }
  });
  return (
    <div className="cols">
      <div className="side">
        <section className="card" aria-labelledby="bl-h">
          <h2 id="bl-h">النشرات</h2>
          <span className="mu">مسودة كل أسبوع بأحكامه المعتمدة والأكثر انتشارًا وما عاد. لا تُنشر إلا بعد أن يعتمدها المحرر، ولا تقييم مواقع فيها.</span>
          {d.can_edit && <button className="btn pri" onClick={() => create()} disabled={busy}>{busy ? "يُنشئ…" : "أنشئ الآن"}</button>}
          {existing && (
            <div className="msg warn" role="alertdialog" aria-label="مسودة موجودة">
              توجد مسودة لهذا الأسبوع: «{existing.title}». افتحها؟
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 6 }}>
                <button className="btn sm pri" onClick={() => { setExisting(null); nav(`/observatory/bulletin/${existing.id}`); }}>افتح المسودة</button>
                <button className="btn sm" onClick={() => create(true)} disabled={busy}>أنشئ نسخة جديدة</button>
              </div>
            </div>
          )}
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
            <TimeField value={sc.time} disabled={!sc.enabled} onChange={(time) => setSc({ ...sc, time })} />
          </div>
          <button className="btn sm" disabled={busy}>حفظ الموعد</button>
        </form>
      ) : <span className="mu">{d.schedule.enabled ? `كل ${d.days[d.schedule.weekday]} الساعة ${d.schedule.time}.` : "متوقفة؛ يفعّلها المحرر."}</span>}
      <span className="mu">المسودة تغطي الأيام السبعة السابقة للموعد، وتصل تنبيهًا للفريق. لا يُنشر شيء تلقائيًا.</span>
      {d.can_manage && (
        <label className="chk"><input type="checkbox" checked={d.public} disabled={busy}
          onChange={(e) => save({ public: e.target.checked }, "/api/observatory/bulletins-public", e.target.checked ? "فُعّلت الصفحة العامة." : "أُوقفت الصفحة العامة.")} />
          صفحة عامة للنشرات المعتمدة فقط</label>
      )}
      {d.public && <PublicLink />}
      {d.can_approve && <TipChannel onSaved={(t) => setMsg({ k: "ok", t })} />}
      {msg && <div className={`msg ${msg.k}`} role="status">{msg.t}</div>}
    </section>
  );
}

/** الساعة بنظام 24 ساعة بأرقام واضحة («09:00»، «21:30») بدل منتقي المتصفح الذي يعرض «09:00 AM». */
export function TimeField({ value, onChange, disabled }: { value: string; onChange: (v: string) => void; disabled?: boolean }) {
  const [h, m] = (value || "09:00").split(":");
  const mins = Array.from({ length: 12 }, (_, i) => String(i * 5).padStart(2, "0"));
  if (!mins.includes(m)) mins.push(m);
  return (
    <fieldset className="fld" style={{ flex: "1 1 140px", border: 0, padding: 0, margin: 0 }}>
      <legend style={{ padding: 0 }}>الساعة (من 00 إلى 23)</legend>
      <span style={{ display: "flex", gap: 4, direction: "ltr" }}>
        <select className="inp" aria-label="الساعة" value={h} disabled={disabled} onChange={(e) => onChange(`${e.target.value}:${m}`)}>
          {Array.from({ length: 24 }, (_, i) => String(i).padStart(2, "0")).map((x) => <option key={x} value={x}>{x}</option>)}
        </select>
        <span aria-hidden="true" style={{ alignSelf: "center" }}>:</span>
        <select className="inp" aria-label="الدقيقة" value={m} disabled={disabled} onChange={(e) => onChange(`${h}:${e.target.value}`)}>
          {mins.map((x) => <option key={x} value={x}>{x}</option>)}
        </select>
      </span>
    </fieldset>
  );
}

/** قناة البلاغات في خاتمة النشرة («أرسله إلينا»): رقم واتساب أو بريد أو رابط عام للمؤسسة، لا يُحذف من النص المنشور. */
function TipChannel({ onSaved }: { onSaved: (t: string) => void }) {
  const [v, setV] = useState<string | null>(null);
  const [busy, submit] = useSubmit();
  const save = () => submit(async () => {
    const r = await api<{ tip_channel: string }>("/api/observatory/bulletins-tip", { method: "PUT", body: { text: v ?? "" } });
    setV(r.tip_channel); onSaved(r.tip_channel ? "حُفظت قناة البلاغات، وتظهر في خاتمة النشرات الجديدة." : "أُزيلت قناة البلاغات.");
  });
  return (
    <label className="fld">قناة البلاغات في خاتمة النشرة («أرسله إلينا»)
      <span style={{ display: "flex", gap: 6 }}>
        <input className="inp f" value={v ?? ""} placeholder="مثل: واتساب 07xxxxxxxx أو tips@example.org" onChange={(e) => setV(e.target.value)} />
        <button type="button" className="btn sm" disabled={busy || v === null} onClick={save}>حفظ</button>
      </span>
    </label>
  );
}

function PublicLink() {
  const pb = usePublicBase();
  const url = pb.url("/public/bulletins");
  const [copied, setCopied] = useState(false);
  return (
    <div className="fld">
      <span>رابط الصفحة العامة (انسخه وشاركه)</span>
      <span style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
        <a href="/public/bulletins" target="_blank" rel="noreferrer" style={{ overflowWrap: "anywhere" }}><bdi dir="ltr">{url}</bdi></a>
        <button type="button" className="btn sm" onClick={() => { navigator.clipboard?.writeText(url).then(() => setCopied(true)).catch(() => {}); }}>
          {copied ? "نُسخ" : "انسخ الرابط"}</button>
      </span>
      {pb.internal("/public/bulletins") && <span className="msg warn" role="note">{INTERNAL_WARNING}</span>}
    </div>
  );
}

/** محرر نص القسم: عريض وقوائم كما ستظهر، والنص الملصوق يدخل نصًا بلا تنسيق. */
function RichBody({ value, onChange, disabled, label, onFocus }: {
  value: string; onChange: (v: string) => void; disabled: boolean; label: string; onFocus: (el: HTMLDivElement) => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const last = useRef<string | null>(null);
  useEffect(() => {
    const el = ref.current;
    if (el && value !== last.current) { el.innerHTML = mdToHtml(value); last.current = value; }
  }, [value]);
  const emit = () => { const el = ref.current; if (!el) return; const md = htmlToMd(el); last.current = md; onChange(md); };
  return (
    <div ref={ref} className="inp ob-rich" role="textbox" aria-multiline="true" aria-label={label} contentEditable={!disabled}
      suppressContentEditableWarning tabIndex={0} dir="auto"
      onFocus={(e) => { document.execCommand("defaultParagraphSeparator", false, "p"); onFocus(e.currentTarget); }}
      onInput={emit} onBlur={emit}
      onPaste={(e) => { e.preventDefault(); document.execCommand("insertText", false, e.clipboardData.getData("text/plain")); }} />
  );
}

function Editor({ id, canEdit, canApprove, onChanged }: { id: number; canEdit: boolean; canApprove: boolean; onChanged: () => void }) {
  const l = useLoad(() => api<Full>(`/api/observatory/bulletins/${id}`), [id], { notFound: true });
  const [title, setTitle] = useState("");
  const [secs, setSecs] = useState<Section[]>([]);
  const [base, setBase] = useState<string>("");
  const [dirty, setDirty] = useState(false);
  const [preview, setPreview] = useState<boolean | null>(null);
  const [checked, setChecked] = useState(false);
  const [theirs, setTheirs] = useState<Full | null>(null);
  const [msg, setMsg] = useState<Msg>(null);
  const [busy, submit] = useSubmit();
  const focused = useRef<HTMLDivElement | null>(null);
  const b = l.data;
  // نسخة الخادم تحل محل النص المحلي فقط حين لا تعديلات غير محفوظة (لا يُمحى ما كتبه المحرر عند تعارض)
  useEffect(() => { if (b && !dirty) { setTitle(b.title); setSecs(b.sections); setBase(b.updated_at ?? ""); } }, [b]); // eslint-disable-line react-hooks/exhaustive-deps
  // أي تعديل أو تثبيت بعد علامة «راجعتُ الخصوصية» يطلبها من جديد: قد يعيد قسم جديد اسمًا (s6 #13)
  useEffect(() => { setChecked(false); }, [b?.updated_at, b?.pinned]);
  // النشرة المعتمدة تُفتح «معاينة» لا «تحرير»
  useEffect(() => { if (b && preview === null) setPreview(b.status === "approved"); }, [b]); // eslint-disable-line react-hooks/exhaustive-deps
  if (l.notFound) return <section className="card"><span className="mu">هذه النشرة غير موجودة (ربما حُذفت).</span></section>;
  if (!b) return <LoadState l={l} what="النشرة" />;
  const set = (i: number, patch: Partial<Section>) => { setSecs((cur) => cur.map((s, k) => (k === i ? { ...s, ...patch } : s))); setDirty(true); };
  const move = (i: number, dir: -1 | 1) => {
    const j = i + dir;
    if (j < 0 || j >= secs.length) return;
    const n = [...secs]; [n[i], n[j]] = [n[j], n[i]]; setSecs(n); setDirty(true);
  };
  const fmt = (i: number, kind: "bold" | "bullet") => {
    const el = document.querySelector<HTMLDivElement>(`[data-sec="${i}"] .ob-rich`);
    if (!el) return;
    if (focused.current !== el) { el.focus(); const r = document.createRange(); r.selectNodeContents(el); r.collapse(false); const sel = window.getSelection(); sel?.removeAllRanges(); sel?.addRange(r); }
    document.execCommand(kind === "bold" ? "bold" : "insertUnorderedList");
    set(i, { body: htmlToMd(el) });
  };
  const save = (overBase?: string) => submit(async () => {
    setMsg(null);
    try {
      const r = await api<Full>(`/api/observatory/bulletins/${id}`, { method: "PUT", body: { title, sections: secs, base_updated_at: overBase ?? base } });
      setDirty(false); setTheirs(null); l.setData(r); setTitle(r.title); setSecs(r.sections); setBase(r.updated_at ?? ""); onChanged();
      setMsg({ k: "ok", t: b.status === "approved" ? "حُفظ. صارت مسودة من جديد وتحتاج اعتماد المحرر." : "حُفظ." });
    } catch (e) {
      setMsg({ k: "err", t: (e as Error).message });
      if (e instanceof ApiError && e.status === 409) {
        try { setTheirs(await api<Full>(`/api/observatory/bulletins/${id}`)); } catch { /* يبقى النص المحلي */ }
      }
    }
  });
  const takeTheirs = () => { if (!theirs) return; setTitle(theirs.title); setSecs(theirs.sections); setBase(theirs.updated_at ?? ""); setDirty(false);
    l.setData(theirs); setTheirs(null); setMsg({ k: "ok", t: "أخذت نسخة الزميل. تعديلك لم يُحفظ." }); };
  const approve = (ok: boolean) => submit(async () => {
    setMsg(null);
    try {
      const r = await api<Full>(`/api/observatory/bulletins/${id}/approve`, { method: "POST", body: { approve: ok, base_updated_at: base, privacy_checked: checked } });
      l.setData(r); setBase(r.updated_at ?? ""); onChanged();
      setMsg({ k: r.warning ? "warn" : "ok", t: ok ? `اعتُمدت النشرة. صدّرها أو انسخ نصها للنشر.${r.warning ? ` ${r.warning}` : ""}` : "أُعيدت مسودة." });
    } catch (e) {
      setMsg({ k: "err", t: (e as Error).message });
      if (e instanceof ApiError && e.status === 409) { setDirty(false); l.reload(); }
    }
  });
  const replace = (name: string, by: string) => submit(async () => {
    setMsg(null);
    try {
      const r = await api<Full & { replaced: number }>(`/api/observatory/bulletins/${id}/privacy/replace`, { method: "POST", body: { name, by } });
      setDirty(false); l.setData(r); setTitle(r.title); setSecs(r.sections); setBase(r.updated_at ?? ""); onChanged();
      setMsg({ k: "ok", t: `استُبدل «${name}» بـ«${by}».` });
    } catch (e) { setMsg({ k: "err", t: (e as Error).message }); }
  });
  const pin = (claim_id: number | null) => submit(async () => {
    setMsg(null);
    try {
      const r = await api<Full>(`/api/observatory/bulletins/${id}/pin`, { method: "PUT", body: { claim_id } });
      setDirty(false); l.setData(r); setTitle(r.title); setSecs(r.sections); setBase(r.updated_at ?? ""); onChanged();
      setMsg({ k: "ok", t: claim_id ? "ثُبّتت «أهم شائعة» أول النشرة." : "أُزيل التثبيت." });
    } catch (e) { setMsg({ k: "err", t: (e as Error).message }); }
  });
  const flags = b.privacy ?? [];
  const approved = b.status === "approved";
  const unverified = b.data?.unverified_spread ?? [];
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
      {approved ? <div className="msg ok">اعتمدها {b.approved_by || "المحرّر"} في {fmtDateTimeAr(b.approved_at)}. أي تعديل يعيدها مسودة.</div>
        : <div className="msg warn">مسودة: لا تُنشر قبل أن يعتمدها المحرّر.{dirty ? " لديك تعديلات لم تُحفظ." : ""}</div>}
      {theirs && (
        <div className="msg warn" role="region" aria-label="نسختك ونسخة الزميل">
          <b>عدّل {theirs.updated_by || "زميل"} النشرة في الأثناء.</b> تعديلك باقٍ هنا لم يُمحَ. قارن ثم اختر:
          <div className="ob-compare">
            <div><h3>نسختك (لم تُحفظ)</h3><Preview sections={secs} /></div>
            <div><h3>نسخة الزميل المحفوظة</h3><Preview sections={theirs.sections} /></div>
          </div>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            <button className="btn sm pri" onClick={() => save(theirs.updated_at ?? "")} disabled={busy}>احفظ نسختي فوق نسخة الزميل</button>
            <button className="btn sm" onClick={takeTheirs} disabled={busy}>خذ نسخة الزميل</button>
          </div>
        </div>
      )}
      {flags.length > 0 && !approved && (
        <div className="msg warn" role="region" aria-label="الخصوصية">
          <b>أسماء قد تكون لأشخاص عاديين.</b> الهواتف والبريد وأرقام الهوية والحسابات حُذفت تلقائيًا. هذه الأسماء يقرر فيها المحرر: أبقِها إن كان صاحبها شخصية عامة، أو استبدلها.
          <ul className="ob-flags">
            {flags.map((f, i) => (
              <li key={i}><mark>{f.text}</mark> <span className="mu">({f.section_title}: {f.why}{f.estimate ? ` · ${f.estimate.label} ${f.estimate.pct}%` : ""})</span>
                {canEdit && ["مواطن", "مواطنة", "شخص"].map((x) => (
                  <button key={x} type="button" className={`btn sm${x === f.suggestion ? " pri" : ""}`} disabled={busy || dirty}
                    onClick={() => replace(f.text, x)}>استبدل بـ«{x}»</button>
                ))}
              </li>
            ))}
          </ul>
          {canApprove && <label className="chk"><input type="checkbox" checked={checked} onChange={(e) => setChecked(e.target.checked)} />
            <span><b>راجعتُ الخصوصية</b>: ما بقي من أسماء لشخصيات عامة أو بموافقة أصحابها.</span></label>}
        </div>
      )}
      {canEdit && !approved && (b.data?.verdicts?.length ?? 0) > 0 && (
        <label className="fld">«أهم شائعة» أول النشرة (اختياري)
          <select className="inp" value={b.pinned ?? ""} disabled={busy || dirty} onChange={(e) => pin(e.target.value ? Number(e.target.value) : null)}>
            <option value="">دون تثبيت</option>
            {b.data!.verdicts!.map((v) => <option key={v} value={v}>#{v}: {b.pin_options?.[String(v)] ?? "شائعة"}</option>)}
          </select></label>
      )}
      {approved && (b.views || b.shares) ? <span className="mu">الصفحة العامة: {countAr(b.views ?? 0, { one: "مشاهدة", two: "مشاهدتان", few: "مشاهدات", many: "مشاهدة", fem: true, zero: "لا مشاهدات" })} · {countAr(b.shares ?? 0, { one: "مشاركة", two: "مشاركتان", few: "مشاركات", many: "مشاركة", fem: true, zero: "لا مشاركات" })} (عدّاد بسيط دون ملفات تعريف).</span> : null}
      {canApprove && unverified.length > 0 && (
        <details className="tech">
          <summary className="mu">{unverified.length === 2 ? "شائعتان انتشرتا ولم يصدر حكمهما بعد، فلا تدخلان النشرة" : `${countAr(unverified.length, W.claim)} انتشرت ولم يصدر حكمها بعد، فلا تدخل النشرة`}</summary>
          <ul>{unverified.map((x) => <li key={x.id}><Link to={`/claims/${x.id}`} dir="auto">{x.text}</Link></li>)}</ul>
        </details>
      )}
      {preview ? (<><h2>{title}</h2><Preview sections={secs} /></>) : (
        <>
          <label className="fld">عنوان النشرة<input className="inp" value={title} disabled={!canEdit} onChange={(e) => { setTitle(e.target.value); setDirty(true); }} /></label>
          {secs.map((s, i) => (
            <fieldset key={`${s.key}-${i}`} className="ob-sec" data-sec={i}>
              <legend className="sr-only">القسم {i + 1}</legend>
              <div style={{ display: "flex", gap: 6, alignItems: "flex-end", flexWrap: "wrap" }}>
                <label className="fld" style={{ flex: "1 1 200px" }}>عنوان القسم {i + 1}
                  <input className="inp" value={s.title} disabled={!canEdit} onChange={(e) => set(i, { title: e.target.value })} /></label>
                {canEdit && <>
                  <button type="button" className="btn sm" onMouseDown={(e) => e.preventDefault()} onClick={() => fmt(i, "bullet")} aria-label={`بند قائمة في القسم ${i + 1}`}>• بند</button>
                  <button type="button" className="btn sm" onMouseDown={(e) => e.preventDefault()} onClick={() => fmt(i, "bold")} aria-label={`نص عريض في القسم ${i + 1}`}><b>ع</b> عريض</button>
                  <button type="button" className="btn sm" onClick={() => move(i, -1)} disabled={i === 0} aria-label={`انقل القسم ${i + 1} إلى الأعلى`}>↑</button>
                  <button type="button" className="btn sm" onClick={() => move(i, 1)} disabled={i === secs.length - 1} aria-label={`انقل القسم ${i + 1} إلى الأسفل`}>↓</button>
                  <button type="button" className="btn sm danger" onClick={() => { setSecs(secs.filter((_, k) => k !== i)); setDirty(true); }} disabled={secs.length <= 1}
                    aria-label={`احذف القسم ${i + 1}`}>حذف</button>
                </>}
              </div>
              <RichBody value={s.body} disabled={!canEdit} label={`نص القسم: ${s.title}`} onChange={(body) => set(i, { body })}
                onFocus={(el) => { focused.current = el; }} />
            </fieldset>
          ))}
          {canEdit && <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} onClick={() => { setSecs([...secs, { key: `s${Date.now()}`, title: "قسم جديد", body: "" }]); setDirty(true); }}>إضافة قسم</button>}
          <span className="mu">يظهر النص هنا كما سيُنشر. حدّد كلمات ثم اضغط «عريض»، أو ضع المؤشر في سطر واضغط «• بند».</span>
        </>
      )}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        {canEdit && <button className="btn pri" onClick={() => save()} disabled={busy || !dirty}>{busy ? "يحفظ…" : "حفظ التعديلات"}</button>}
        {canApprove && !approved && <button className="btn" onClick={() => approve(true)} disabled={busy || dirty || (flags.length > 0 && !checked)}
          title={dirty ? "احفظ التعديلات أولًا" : flags.length && !checked ? "راجع الأسماء وضع علامة «راجعتُ الخصوصية»" : undefined}>اعتماد النشرة</button>}
        {canApprove && approved && <button className="btn" onClick={() => approve(false)} disabled={busy}>إعادتها مسودة</button>}
      </div>
      {canApprove && !approved && dirty && <span className="why-disabled" role="note">احفظ التعديلات أولًا، ثم اعتمد النشرة.</span>}
      {canApprove && !approved && !dirty && flags.length > 0 && !checked && <span className="why-disabled" role="note">ضع علامة «راجعتُ الخصوصية» بعد مراجعة الأسماء، ثم اعتمد النشرة.</span>}
      {!canApprove && !approved && <span className="mu">الاعتماد للمحرّر. احفظ تعديلاتك وسيراها.</span>}
      {msg && <div className={`msg ${msg.k}`} role="status">{msg.t}</div>}
    </section>
  );
}
