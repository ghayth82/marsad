// «دفتر المصادر»: المصادر البشرية لكل صحفي، مشفّرة وخاصة به ما لم يشاركها مع زميل بالاسم.
import { PasswordInput } from "../../ui/PasswordInput";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, apiForm } from "../../api";
import { ClaimPicker, type PickedClaim } from "../../components/ClaimPicker";
import { DropZone } from "../../components/DropZone";
import { ExportMenu } from "../../components/ExportMenu";
import { countAr, fmtDateAr, fmtDateTimeAr } from "../../lib/i18n";
import { DateField } from "../../ui/DateField";
import { LoadState, useLoad, useSubmit } from "../../ui/LoadState";
import { SplitPane, useMinWidth } from "../../ui/SplitPane";
import { useDialog } from "../../ui/useDialog";
import "../../styles/desk.css";

export type Method = { kind: string; value: string; label?: string };
export type ContactRow = {
  id: number; name: string; title: string; org: string; field: string; methods: Method[]; reliability: number | null; reliability_ar: string;
  reliability_reason: string; notes: string; mine: boolean; owner: string; shared_with: { id: number; name: string }[];
  last_contacted_at: string | null; unreadable?: boolean; locked?: boolean;
};
type Link_ = { id: number; kind: string; target_id: number; title: string; path: string; note: string };
type Log = { id: number; at: string; method: string; method_ar: string; note: string; by: string };
type Full = ContactRow & { links: Link_[]; log: Log[] };
type Meta = { methods: Record<string, string>; log_methods: Record<string, string>; reliability: Record<string, string> };

const SOURCES = { one: "مصدر", two: "مصدران", few: "مصادر", many: "مصدرًا", zero: "لا مصادر" };
const EMPTY = { name: "", title: "", org: "", field: "", methods: [{ kind: "mobile", value: "" }] as Method[], reliability: "" as string | number, reliability_reason: "", notes: "" };

/** نجوم الموثوقية (1–5) مع نصها لقارئ الشاشة. */
export function Stars({ n, label }: { n: number | null; label?: string }) {
  if (!n) return <span className="mu" style={{ fontSize: 13 }}>دون تقدير</span>;
  return <span className="stars" role="img" aria-label={`الموثوقية ${n} من 5${label ? `: ${label}` : ""}`} title={label}>
    {"★".repeat(n)}<span className="off">{"★".repeat(5 - n)}</span></span>;
}

/** رابط مباشر لطريقة التواصل (اتصال، بريد) حين يمكن. */
export function methodHref(m: Method): string | null {
  const v = m.value.trim();
  if (m.kind === "email" && /^[^\s@]+@[^\s@]+$/.test(v)) return `mailto:${v}`;
  if (["phone", "mobile", "whatsapp", "signal"].includes(m.kind) && /^[+\d][\d\s-]{2,}$/.test(v)) return `tel:${v.replace(/[\s-]/g, "")}`;
  return null;
}

export function Contacts() {
  const { id } = useParams();
  const nav = useNavigate();
  const wide = useMinWidth(1000);
  const [q, setQ] = useState("");
  const [field, setField] = useState("");
  const [minRel, setMinRel] = useState(0);
  const [scope, setScope] = useState("all");
  const [creating, setCreating] = useState(false);
  const [importing, setImporting] = useState(false);
  const [debounced, setDebounced] = useState("");
  useEffect(() => { const t = setTimeout(() => setDebounced(q), 250); return () => clearTimeout(t); }, [q]);
  const l = useLoad(() => api<{ contacts: ContactRow[]; fields: string[] }>(`/api/contacts?q=${encodeURIComponent(debounced)}&field=${encodeURIComponent(field)}&min_reliability=${minRel}&scope=${scope}`),
    [debounced, field, minRel, scope], { keep: true });
  const meta = useLoad(() => api<Meta>("/api/contacts/meta"), []);
  const sel = id && /^\d+$/.test(id) ? Number(id) : null;
  const open = (cid: number | null) => nav(cid ? `/contacts/${cid}` : "/contacts");

  const list = (
    <section className="card" aria-labelledby="ct-h">
      <div className="desk-head">
        <h2 id="ct-h">جهات الاتصال</h2>
        <button className="btn sm pri" onClick={() => { setCreating(true); open(null); }}>مصدر جديد</button>
        <button className="btn sm" onClick={() => setImporting(true)}>استيراد</button>
        <ExportMenu href="/api/contacts/export" formats={["xlsx", "csv"]} title="تصدير جهات الاتصال" />
        <a className="btn sm" href="/api/contacts/export?fmt=vcf" download data-hint="بطاقات جهات الاتصال (vCard) تفتحها في الهاتف أو البريد.">بطاقات جهات الاتصال (vCard)</a>
      </div>
      <div className="desk-private" role="note">جهات اتصالك خاصة بك: مشفّرة بمفتاح لا يفتحه إلا أنت ومن تشاركها معه بالاسم، فلا يقرؤها المدير من البرنامج ولا من يملك نسخة من القاعدة أو النسخ الاحتياطية. ولا تظهر في البحث العام. ما لا يحميه: التشفير يجري على الخادم، فمن يتحكم بالخادم نفسه ويغيّر البرنامج عليه يستطيع التقاط كلمة مرورك عند دخولك التالي؛ للمصادر الأشد حساسية لا تكتب ما يدل عليها هنا.</div>
      <Vault onChange={() => l.reload()} />
      <div className="desk-filters">
        <input className="inp" type="search" aria-label="ابحث في جهات الاتصال" placeholder="ابحث بالاسم أو الجهة أو المجال…" value={q} onChange={(e) => setQ(e.target.value)} />
        <select className="inp" aria-label="صفِّ حسب المجال" value={field} onChange={(e) => setField(e.target.value)}>
          <option value="">كل المجالات</option>{(l.data?.fields ?? []).map((f) => <option key={f}>{f}</option>)}
        </select>
        <select className="inp" aria-label="صفِّ حسب الموثوقية" value={minRel} onChange={(e) => setMinRel(Number(e.target.value))}>
          <option value={0}>أي موثوقية</option>{[3, 4, 5].map((n) => <option key={n} value={n}>{n} فأكثر</option>)}
        </select>
        <select className="inp" aria-label="مصادري أو المشتركة" value={scope} onChange={(e) => setScope(e.target.value)}>
          <option value="all">مصادري وما شوركته</option><option value="mine">مصادري فقط</option><option value="shared">ما شاركه زملائي معي</option>
        </select>
      </div>
      <LoadState l={l} what="جهات الاتصال" />
      {l.data && <span className="mu">{countAr(l.data.contacts.length, SOURCES)}</span>}
      {l.data && !l.data.contacts.length && !q && !field && !minRel && scope === "all" && (
        <span className="mu">لا جهات اتصال بعد. أضف أول مصدر بزر «مصدر جديد»، أو استورد قائمة من Excel أو بطاقات جهات الاتصال من الهاتف (vCard).</span>)}
      {l.data?.contacts.map((c) => (
        <div key={c.id} className={`row clickable${sel === c.id ? " on" : ""}`} role="button" tabIndex={0} data-contact={c.id}
          onClick={() => { setCreating(false); open(c.id); }} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setCreating(false); open(c.id); } }}>
          <span className="f"><b>{c.name}</b><span className="mu">{[c.title, c.org].filter(Boolean).join(" · ") || "—"}{!c.mine && ` · شاركه ${c.owner}`}</span></span>
          {c.field && <span className="pill p-n">{c.field}</span>}
          <Stars n={c.reliability} label={c.reliability_ar} />
          <span className="mu" style={{ fontSize: 13 }}>{c.last_contacted_at ? `آخر تواصل ${fmtDateAr(c.last_contacted_at)}` : "لم يُسجَّل تواصل"}</span>
        </div>
      ))}
    </section>
  );
  const detail = creating ? (
    <ContactForm meta={meta.data} fields={l.data?.fields ?? []} onCancel={() => setCreating(false)}
      onSaved={(c) => { setCreating(false); l.reload(); open(c.id); }} />
  ) : sel ? <ContactView key={sel} id={sel} meta={meta.data} fields={l.data?.fields ?? []} onChanged={() => l.reload()} onDeleted={() => { l.reload(); open(null); }} />
    : <section className="card"><span className="mu">اختر مصدرًا من القائمة لترى تفاصيله وسجل التواصل معه، أو أضف مصدرًا جديدًا.</span></section>;
  return (
    <div className="desk-page">
      {wide ? <SplitPane id="contacts" first={list} second={detail} defaultRatio={0.48} minFirst={380} minSecond={420} label="اسحب لتغيير عرض القائمة والتفاصيل" />
        : (sel || creating) ? <><button className="btn sm" style={{ alignSelf: "flex-start" }} onClick={() => { setCreating(false); open(null); }}>→ إلى القائمة</button>{detail}</> : list}
      {importing && <ImportDialog onClose={() => setImporting(false)} onDone={() => { setImporting(false); l.reload(); }} />}
    </div>
  );
}

function ContactForm({ meta, fields, initial, onCancel, onSaved }: { meta: Meta | null; fields: string[]; initial?: Full; onCancel: () => void; onSaved: (c: Full) => void }) {
  const [f, setF] = useState(() => initial ? { ...initial, reliability: initial.reliability ?? "", methods: initial.methods.length ? initial.methods : [{ kind: "mobile", value: "" }] } : EMPTY);
  const [err, setErr] = useState("");
  const [dup, setDup] = useState(false);  // في الدفتر مصدر بالاسم نفسه: يُضاف ثانيًا بتأكيد صريح فقط
  const [busy, submit] = useSubmit();
  const methods = meta?.methods ?? { mobile: "جوال", phone: "هاتف", email: "بريد", other: "أخرى" };
  const rel = meta?.reliability ?? {};
  const setM = (i: number, m: Partial<Method>) => setF({ ...f, methods: f.methods.map((x, k) => (k === i ? { ...x, ...m } : x)) });
  return (
    <section className="card" aria-labelledby="cf-h">
      <h2 id="cf-h">{initial ? `تعديل «${initial.name}»` : "مصدر جديد"}</h2>
      <form className="desk-form" onSubmit={(e) => { e.preventDefault(); submit(async () => {
        setErr("");
        try {
          const body = { ...f, reliability: f.reliability === "" ? null : Number(f.reliability), methods: f.methods.filter((m) => m.value.trim()),
            ...(!initial && dup ? { allow_duplicate: true } : {}) };
          const c = await api<Full>(initial ? `/api/contacts/${initial.id}` : "/api/contacts", { method: initial ? "PUT" : "POST", body });
          setDup(false); onSaved(c);
        } catch (x) {
          setDup(!!(x as { data?: { duplicate?: boolean } }).data?.duplicate);
          setErr((x as Error).message);
        }
      }); }}>
        <div className="two">
          <label className="fld">الاسم<input className="inp" required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
          <label className="fld">الصفة<input className="inp" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} placeholder="مهندس، ناطق إعلامي…" /></label>
          <label className="fld">الجهة<input className="inp" value={f.org} onChange={(e) => setF({ ...f, org: e.target.value })} /></label>
          <label className="fld">المجال<input className="inp" list="ct-fields" value={f.field} onChange={(e) => setF({ ...f, field: e.target.value })} placeholder="صحة، مياه، قضاء…" /></label>
          <datalist id="ct-fields">{fields.map((x) => <option key={x} value={x} />)}</datalist>
        </div>
        <fieldset className="desk-form" style={{ border: 0, padding: 0, margin: 0 }}>
          <legend className="mu" style={{ fontWeight: 600 }}>طرق التواصل</legend>
          {f.methods.map((m, i) => (
            <div key={i} className="method-row">
              <select className="inp" aria-label={`نوع الطريقة ${i + 1}`} value={m.kind} onChange={(e) => setM(i, { kind: e.target.value })}>
                {Object.entries(methods).map(([k, ar]) => <option key={k} value={k}>{ar}</option>)}</select>
              <input className="inp" aria-label={`الطريقة ${i + 1}`} dir="auto" value={m.value} onChange={(e) => setM(i, { value: e.target.value })} />
              <button type="button" className="btn sm" aria-label={`احذف الطريقة ${i + 1}`} onClick={() => setF({ ...f, methods: f.methods.filter((_, k) => k !== i) })}>✕</button>
            </div>
          ))}
          <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} onClick={() => setF({ ...f, methods: [...f.methods, { kind: "phone", value: "" }] })}>أضف طريقة</button>
        </fieldset>
        <div className="two">
          <label className="fld">الموثوقية<select className="inp" aria-label="الموثوقية" value={String(f.reliability)} onChange={(e) => setF({ ...f, reliability: e.target.value })}>
            <option value="">دون تقدير</option>{[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n} — {rel[String(n)] ?? ""}</option>)}</select></label>
          <label className="fld">سبب التقدير<input className="inp" value={f.reliability_reason} onChange={(e) => setF({ ...f, reliability_reason: e.target.value })} placeholder="مثال: صدقت معلوماته في ثلاث قصص" /></label>
        </div>
        <label className="fld">ملاحظات<textarea className="inp" rows={3} value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} /></label>
        {err && <div className={`msg ${dup ? "warn" : "err"}`} role="alert">{err}</div>}
        <div style={{ display: "flex", gap: 8 }}>
          <button className="btn pri" disabled={busy || !f.name.trim()}>{busy ? "يُحفظ…" : dup ? "أضفه مصدرًا ثانيًا بالاسم نفسه" : "حفظ"}</button>
          <button type="button" className="btn" onClick={onCancel}>إلغاء</button>
        </div>
      </form>
    </section>
  );
}

function ContactView({ id, meta, fields, onChanged, onDeleted }: { id: number; meta: Meta | null; fields: string[]; onChanged: () => void; onDeleted: () => void }) {
  const l = useLoad(() => api<Full>(`/api/contacts/${id}`), [id], { notFound: true });
  const [editing, setEditing] = useState(false);
  const [sharing, setSharing] = useState(false);
  const [confirmDel, setConfirmDel] = useState(false);
  const [msg, setMsg] = useState<{ k: string; t: string } | null>(null);
  const [busy, submit] = useSubmit();
  const c = l.data;
  if (l.notFound) return <section className="card"><div className="msg warn">هذا المصدر غير موجود في جهات اتصالك؛ ربما حذفه صاحبه أو أوقف مشاركته معك.</div></section>;
  if (!c) return <section className="card"><LoadState l={l} what="المصدر" /></section>;
  if (editing) return <ContactForm meta={meta} fields={fields} initial={c} onCancel={() => setEditing(false)} onSaved={(x) => { setEditing(false); l.setData(x); onChanged(); }} />;
  const act = (fn: () => Promise<Full>, ok: string) => submit(async () => {
    setMsg(null);
    try { l.setData(await fn()); onChanged(); setMsg({ k: "ok", t: ok }); return true; } catch (x) { setMsg({ k: "err", t: (x as Error).message }); return false; }
  });
  return (
    <section className="card" aria-labelledby="cv-h" data-contact-view={c.id}>
      <div className="desk-head">
        <h2 id="cv-h">{c.name}</h2>
        {c.mine && <button className="btn sm" onClick={() => setEditing(true)}>تعديل</button>}
        {c.mine && <button className="btn sm" onClick={() => setSharing(!sharing)} aria-expanded={sharing}>مشاركة</button>}
        {c.mine && <button className="btn sm danger" onClick={() => setConfirmDel(true)}>حذف</button>}
      </div>
      {!c.mine && <div className="desk-private">شاركه معك {c.owner}. تراه وتسجّل تواصلك معه، ويعدّله صاحبه فقط.</div>}
      {c.mine && <span className="mu">{c.shared_with.length ? `مشترك مع: ${c.shared_with.map((s) => s.name).join("، ")}` : "خاص بك وحدك."}</span>}
      {confirmDel && (
        <div className="msg warn" role="alertdialog" aria-label="تأكيد الحذف" style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
          <span>حذف «{c.name}» وسجل التواصل معه نهائيًا؟</span>
          <button className="btn sm danger" disabled={busy} onClick={() => submit(async () => { try { await api(`/api/contacts/${c.id}`, { method: "DELETE" }); onDeleted(); } catch (x) { setMsg({ k: "err", t: (x as Error).message }); } })}>نعم، احذف</button>
          <button className="btn sm" onClick={() => setConfirmDel(false)}>إلغاء</button>
        </div>
      )}
      {sharing && <SharePicker c={c} onSaved={(x) => { l.setData(x); setSharing(false); onChanged(); setMsg({ k: "ok", t: x.shared_with.length ? "حُفظت المشاركة." : "صار المصدر خاصًا بك وحدك." }); }} />}
      {msg && <div className={`msg ${msg.k}`} role={msg.k === "err" ? "alert" : "status"}>{msg.t}</div>}
      <dl className="kv">
        <dt>الصفة</dt><dd>{c.title || "—"}</dd>
        <dt>الجهة</dt><dd>{c.org || "—"}</dd>
        <dt>المجال</dt><dd>{c.field || "—"}</dd>
        <dt>الموثوقية</dt><dd><Stars n={c.reliability} label={c.reliability_ar} /> {c.reliability_ar}{c.reliability_reason && <span className="mu"> — {c.reliability_reason}</span>}</dd>
        <dt>التواصل</dt><dd>{c.methods.length ? c.methods.map((m, i) => {
          const href = methodHref(m);
          return <div key={i}>{meta?.methods[m.kind] ?? m.kind}: {href ? <a href={href} dir="ltr">{m.value}</a> : <bdi>{m.value}</bdi>}</div>;
        }) : "—"}</dd>
        <dt>آخر تواصل</dt><dd>{c.last_contacted_at ? fmtDateAr(c.last_contacted_at) : "لم يُسجَّل"}</dd>
        {c.notes && <><dt>ملاحظات</dt><dd style={{ whiteSpace: "pre-wrap" }}>{c.notes}</dd></>}
      </dl>
      <LogBox c={c} meta={meta} onAdd={(b) => act(() => api<Full>(`/api/contacts/${c.id}/log`, { method: "POST", body: b }), "سُجّل التواصل.")} busy={busy} />
      <LinksBox c={c} busy={busy}
        onLink={(kind, target_id, note) => act(() => api<Full>(`/api/contacts/${c.id}/links`, { method: "POST", body: { kind, target_id, note } }), "رُبط المصدر.")}
        onUnlink={(lid) => act(() => api<Full>(`/api/contacts/${c.id}/links/${lid}`, { method: "DELETE" }), "أُزيل الربط.")} />
    </section>
  );
}

function SharePicker({ c, onSaved }: { c: Full; onSaved: (c: Full) => void }) {
  const l = useLoad(() => api<{ id: number; name: string }[]>("/api/contacts/colleagues"), []);
  const [chosen, setChosen] = useState<Set<number>>(() => new Set(c.shared_with.map((s) => s.id)));
  const [err, setErr] = useState("");
  const [busy, submit] = useSubmit();
  return (
    <div className="msg" style={{ display: "flex", flexDirection: "column", gap: 6 }}>
      <b>شارك هذا المصدر مع زملاء بأسمائهم</b>
      <span className="mu">يرونه ويسجّلون تواصلهم معه، ولا يعدّلونه. ألغِ اختيار الجميع ليعود خاصًا بك.</span>
      <LoadState l={l} what="الزملاء" />
      {l.data && !l.data.length && <span className="mu">لا زملاء لديهم جهات اتصال بعد.</span>}
      {l.data?.map((u) => (
        <label key={u.id} style={{ display: "flex", gap: 8, alignItems: "center" }}>
          <input type="checkbox" checked={chosen.has(u.id)} onChange={(e) => { const s = new Set(chosen); if (e.target.checked) s.add(u.id); else s.delete(u.id); setChosen(s); }} />{u.name}
        </label>
      ))}
      {err && <div className="msg err" role="alert">{err}</div>}
      <button className="btn sm pri" style={{ alignSelf: "flex-start" }} disabled={busy} onClick={() => submit(async () => {
        try { onSaved(await api<Full>(`/api/contacts/${c.id}/share`, { method: "PUT", body: { user_ids: [...chosen] } })); } catch (x) { setErr((x as Error).message); }
      })}>{busy ? "يُحفظ…" : "حفظ المشاركة"}</button>
    </div>
  );
}

const todayIso = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };

function LogBox({ c, meta, onAdd, busy }: { c: Full; meta: Meta | null; onAdd: (b: { at: string; method: string; note: string }) => Promise<boolean | undefined>; busy: boolean }) {
  const [f, setF] = useState({ at: todayIso(), method: "call", note: "" });
  return (
    <section aria-labelledby="lg-h" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      <h3 id="lg-h">سجل التواصل</h3>
      <form className="desk-form" onSubmit={async (e) => { e.preventDefault(); if (await onAdd({ ...f, at: f.at === todayIso() ? "" : f.at })) setF({ ...f, note: "" }); }}>
        <div className="two">
          <DateField label="متى" value={f.at} max={todayIso()} onChange={(v) => setF({ ...f, at: v })} />
          <label className="fld">الوسيلة<select className="inp" aria-label="الوسيلة" value={f.method} onChange={(e) => setF({ ...f, method: e.target.value })}>
            {Object.entries(meta?.log_methods ?? { call: "مكالمة" }).map(([k, ar]) => <option key={k} value={k}>{ar}</option>)}</select></label>
        </div>
        <label className="fld">ماذا قال أو ماذا طلبت<textarea className="inp" rows={2} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} /></label>
        <button className="btn sm pri" style={{ alignSelf: "flex-start" }} disabled={busy}>سجّل التواصل</button>
      </form>
      {!c.log.length && <span className="mu">لا تواصل مسجّل بعد.</span>}
      {c.log.map((x) => (
        <div key={x.id} className="row"><span className="f"><b>{x.method_ar}</b> · {fmtDateTimeAr(x.at)}{x.by && <span className="mu"> · {x.by}</span>}{x.note && <><br /><span>{x.note}</span></>}</span></div>
      ))}
    </section>
  );
}

function LinksBox({ c, busy, onLink, onUnlink }: { c: Full; busy: boolean; onLink: (kind: string, id: number, note: string) => unknown; onUnlink: (lid: number) => unknown }) {
  const [claim, setClaim] = useState<PickedClaim | null>(null);
  const [note, setNote] = useState("");
  const [q, setQ] = useState("");
  const [ents, setEnts] = useState<{ id: number; name: string; kind: string }[]>([]);
  useEffect(() => {
    if (!q.trim()) { setEnts([]); return; }
    let live = true;
    const t = setTimeout(() => api<{ id: number; name: string; kind: string }[]>(`/api/entities?q=${encodeURIComponent(q.trim())}&limit=8`).then((r) => { if (live) setEnts(r); }).catch(() => { if (live) setEnts([]); }), 250);
    return () => { live = false; clearTimeout(t); };
  }, [q]);
  return (
    <section aria-labelledby="ln-h" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      <h3 id="ln-h">استُشير في · مرتبط بـ</h3>
      {!c.links.length && <span className="mu">لم يُربط بشائعة أو شخص أو جهة بعد.</span>}
      {c.links.map((x) => (
        <div key={x.id} className="row">
          <span className="f"><span className="pill p-n">{x.kind === "claim" ? "استُشير في شائعة" : "شخص أو جهة"}</span> <Link to={x.path}>{x.title}</Link>{x.note && <span className="mu"> — {x.note}</span>}</span>
          <button className="btn sm" disabled={busy} onClick={() => onUnlink(x.id)} aria-label={`أزل الربط بـ ${x.title}`}>إزالة</button>
        </div>
      ))}
      <ClaimPicker value={claim} onChange={setClaim} label="اربطه بشائعة استُشير فيها" />
      {claim && <>
        <label className="fld">ماذا قال عن الشائعة (اختياري)<input className="inp" value={note} onChange={(e) => setNote(e.target.value)} /></label>
        <button className="btn sm pri" style={{ alignSelf: "flex-start" }} disabled={busy} onClick={async () => { await onLink("claim", claim.id, note); setClaim(null); setNote(""); }}>اربط بالشائعة</button>
      </>}
      <label className="fld">أو اربطه بشخص أو جهة<input className="inp" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="اكتب الاسم…" /></label>
      {ents.map((e) => (
        <div key={e.id} className="row"><span className="f">{e.name} <span className="mu">({e.kind === "person" ? "شخص" : e.kind === "org" ? "جهة" : "مكان"})</span></span>
          <button className="btn sm" disabled={busy} onClick={async () => { await onLink("entity", e.id, ""); setQ(""); }}>اربط</button></div>
      ))}
    </section>
  );
}

type Preview = { info: { format: string; columns?: Record<string, string>; note?: string }; rows: { line: number; error: string; duplicate: string; data: ContactRow | null }[]; ok: number; errors: number };

function ImportDialog({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const box = useDialog<HTMLDivElement>(onClose);
  const [file, setFile] = useState<File | null>(null);
  const [pv, setPv] = useState<Preview | null>(null);
  const [skip, setSkip] = useState(true);
  const [err, setErr] = useState("");
  const [done, setDone] = useState("");
  const [busy, submit] = useSubmit();
  const send = (f: File, commit: boolean) => {
    const fd = new FormData();
    fd.append("file", f);
    fd.append("commit", commit ? "true" : "false");
    fd.append("skip_duplicates", skip ? "true" : "false");
    return apiForm<Preview & { added?: number; skipped?: number }>("/api/contacts/import", fd);
  };
  const adding = pv ? pv.rows.filter((r) => r.data && !(skip && r.duplicate)).length : 0;
  return (
    <div className="desk-dialog" role="dialog" aria-modal="true" aria-label="استيراد مصادر" onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={box} className="card">
        <h2>استيراد إلى جهات اتصالك</h2>
        <span className="mu">جدول Excel أو CSV فيه عمود «الاسم» (وما شئت من: الصفة، الجهة، المجال، الهاتف، الجوال، البريد، الموثوقية، ملاحظات)، أو ملف بطاقات اتصال ‎.vcf من الهاتف. ترى ما سيُضاف قبل الإضافة.</span>
        <DropZone accept=".csv,.xlsx,.vcf,.vcard,.txt,text/csv,text/vcard" title="اسحب الملف إلى هنا" limits="حتى 10 ميغابايت" chosen={file?.name} busy={busy}
          onFiles={(fs) => { const f = fs[0]; setFile(f); setPv(null); setErr(""); setDone(""); submit(async () => { try { setPv(await send(f, false)); } catch (x) { setErr((x as Error).message); } }); }} />
        {err && <div className="msg err" role="alert">{err}</div>}
        {done && <div className="msg ok" role="status">{done}</div>}
        {pv && <>
          <span className="mu">قُرئ الملف ({pv.info.format}). {pv.ok === 1 ? "مصدر واحد صالح" : pv.ok === 2 ? "مصدران صالحان" : `${countAr(pv.ok, SOURCES)} ${pv.ok >= 3 && pv.ok <= 10 ? "صالحة" : "صالحًا"}`}{pv.errors ? `، و${countAr(pv.errors, { one: "سطر", two: "سطران", few: "أسطر", many: "سطرًا" })} لن يُضاف` : ""}.{pv.info.note ? ` ${pv.info.note}` : ""}</span>
          <div className="table-scroll"><table className="preview-table">
            <thead><tr><th>السطر</th><th>الاسم</th><th>الجهة</th><th>ملاحظة</th></tr></thead>
            <tbody>{pv.rows.slice(0, 200).map((r) => (
              <tr key={r.line}><td>{r.line}</td><td>{r.data?.name ?? "—"}</td><td>{r.data?.org ?? ""}</td>
                <td>{r.error ? <span className="pill p-bad">{r.error}</span> : r.duplicate ? <span className="pill p-warn">{r.duplicate}</span> : <span className="pill p-ok">سيُضاف</span>}</td></tr>
            ))}</tbody></table></div>
          <label style={{ display: "flex", gap: 8, alignItems: "center" }}><input type="checkbox" checked={skip} onChange={(e) => setSkip(e.target.checked)} />تخطَّ الأسماء الموجودة في دفترك أو المكررة في الملف</label>
        </>}
        <div style={{ display: "flex", gap: 8 }}>
          {pv && !done && <button className="btn pri" disabled={busy || !adding} onClick={() => submit(async () => {
            try { const r = await send(file!, true); setDone(`أُضيف ${countAr(r.added ?? 0, SOURCES)} إلى جهات اتصالك.`); setPv(null); setTimeout(onDone, 900); } catch (x) { setErr((x as Error).message); }
          })}>{busy ? "يُضاف…" : `أضف ${adding === 1 ? "مصدرًا واحدًا" : adding === 2 ? "مصدرين" : countAr(adding, SOURCES)}`}</button>}
          <button className="btn" onClick={onClose}>إغلاق</button>
        </div>
      </div>
    </div>
  );
}

type VaultState = { state: "new" | "ready" | "locked"; has_recovery_code: boolean; legacy: number;
  visibility: { private: string; metadata: string; warning: string } };

/** خزنة الدفتر: فتحه في هذه الجلسة، ورمز الاسترداد، والفتح به بعد إعادة تعيين كلمة المرور، وما يراه المدير. */
function Vault({ onChange }: { onChange: () => void }) {
  const [v, setV] = useState<VaultState | null>(null);
  const [pw, setPw] = useState("");
  const [code, setCode] = useState("");
  const [shown, setShown] = useState("");
  const [mode, setMode] = useState<"" | "recover" | "start">("");
  const [confirm, setConfirm] = useState("");
  const [msg, setMsg] = useState<{ kind: "ok" | "err" | "warn"; text: string } | null>(null);
  const [busy, submit] = useSubmit();
  const load = () => api<VaultState>("/api/me/vault").then(setV).catch(() => {});
  useEffect(() => { load(); }, []);
  if (!v) return null;
  const go = (fn: () => Promise<void>) => submit(async () => {
    setMsg(null);
    try { await fn(); await load(); onChange(); } catch (x) {
      const m = (x as Error).message;
      if (m.includes("رمز الاسترداد") && !mode) setMode("recover");
      setMsg({ kind: "err", text: m });
    }
  });
  return (
    <div className="vault" aria-label="خزنة الدفتر" data-vault={v.state}>
      {v.state === "locked" && (
        <form className="msg warn" role="alert" onSubmit={(e) => { e.preventDefault(); if (mode === "recover") go(async () => { await api("/api/me/vault/recover", { method: "POST", body: { code, password: pw } }); setPw(""); setCode(""); setMode(""); setMsg({ kind: "ok", text: "فُتح دفترك برمز الاسترداد." }); }); else if (mode === "start") go(async () => { const r = await api<{ locked_contacts: number }>("/api/me/vault/start-over", { method: "POST", body: { password: pw, confirm } }); setPw(""); setMode(""); setMsg({ kind: "warn", text: `بدأ دفتر جديد. ${countAr(r.locked_contacts, SOURCES)} سابقة بقيت مقفلة (لم تُحذف)؛ إن وجدت رمز الاسترداد القديم افتحها به.` }); }); else go(async () => { await api("/api/me/vault/unlock", { method: "POST", body: { password: pw } }); setPw(""); setMsg({ kind: "ok", text: "فُتح دفترك في هذه الجلسة." }); }); }}
          style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          <b>دفتر مصادرك مقفل في هذه الجلسة.</b>
          <span>{mode === "recover" ? "تغيّرت كلمة مرورك (أعاد المدير تعيينها؟): اكتب رمز الاسترداد الذي حفظته، وكلمة مرورك الحالية." : mode === "start" ? "لمن فقد رمز الاسترداد: دفتر جديد فارغ. المصادر المشفّرة السابقة لا تُحذف، لكنها تبقى مقفلة ولا يفتحها أحد." : "اكتب كلمة مرورك لتفتحه."}</span>
          {mode === "recover" && <label className="fld">رمز الاسترداد<input className="inp" dir="ltr" autoComplete="off" value={code} onChange={(e) => setCode(e.target.value)} placeholder="XXXX-XXXX-XXXX-XXXX-XXXX-XXXX" /></label>}
          <label className="fld">كلمة المرور{mode ? " الحالية" : ""}<PasswordInput className="inp" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} /></label>
          {mode === "start" && <label className="fld">اكتب «دفتر جديد» للتأكيد<input className="inp" value={confirm} onChange={(e) => setConfirm(e.target.value)} /></label>}
          <span style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            <button className="btn sm pri" disabled={busy || !pw}>{mode === "recover" ? "افتح برمز الاسترداد" : mode === "start" ? "ابدأ دفترًا جديدًا" : "افتح الدفتر"}</button>
            {mode !== "recover" && <button type="button" className="btn sm" onClick={() => setMode("recover")}>عندي رمز الاسترداد</button>}
            {mode === "recover" && <button type="button" className="btn sm" onClick={() => setMode("start")}>فقدت الرمز</button>}
            {mode && <button type="button" className="btn sm" onClick={() => setMode("")}>رجوع</button>}
          </span>
        </form>
      )}
      {v.state === "ready" && !v.has_recovery_code && !shown && (
        <div className="msg warn" role="status">
          لم تنشئ رمز الاسترداد بعد: {v.visibility.warning}{" "}
          <button className="btn sm" disabled={busy} onClick={() => go(async () => { const r = await api<{ code: string }>("/api/me/vault/recovery-code", { method: "POST" }); setShown(r.code); })}>أنشئ رمز الاسترداد</button>
        </div>
      )}
      {shown && (
        <div className="msg ok" role="status">
          رمز الاسترداد: <b dir="ltr" style={{ userSelect: "all", letterSpacing: 1 }}>{shown}</b><br />
          اكتبه على ورقة واحفظه بعيدًا عن جهازك. لن يظهر مرة أخرى. هو وحده يفتح دفترك إن نسيت كلمة مرورك.
          {" "}<button className="btn sm" onClick={() => setShown("")}>كتبته</button>
        </div>
      )}
      {msg && <div className={`msg ${msg.kind}`} role="status">{msg.text}</div>}
      <details>
        <summary className="mu" style={{ cursor: "pointer", fontSize: 13 }}>ماذا يرى المدير ومن يملك النسخ؟</summary>
        <p style={{ margin: "6px 0", fontSize: 13 }}><b>لا يراه أحد غيرك:</b> {v.visibility.private}</p>
        <p style={{ margin: "6px 0", fontSize: 13 }}><b>يظهر لمن يدير الخادم:</b> {v.visibility.metadata}</p>
        <p style={{ margin: "6px 0", fontSize: 13 }}><b>تنبيه:</b> {v.visibility.warning}</p>
        {v.state === "ready" && v.has_recovery_code && <button className="btn sm" onClick={() => go(async () => { const r = await api<{ code: string }>("/api/me/vault/recovery-code", { method: "POST" }); setShown(r.code); })}>رمز استرداد جديد (يُبطل السابق)</button>}
      </details>
    </div>
  );
}
