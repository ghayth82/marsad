// «طلبات المعلومات»: متتبّع طلبات الحصول على المعلومات، بمهلة قانونية وتذكير قبلها وعند التأخر.
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, apiForm } from "../../api";
import { DropZone } from "../../components/DropZone";
import { ExportMenu } from "../../components/ExportMenu";
import { countAr, fmtDateAr, fmtDateTimeAr, sizeAr } from "../../lib/i18n";
import { DateField } from "../../ui/DateField";
import { LoadState, useLoad, useSubmit } from "../../ui/LoadState";
import { useCan } from "../../session";
import "../../styles/desk.css";

export type Req = {
  id: number; authority: string; subject: string; details: string; reference: string; submitted_at: string; deadline_days: number; due_at: string;
  status: string; status_ar: string; overdue: boolean; days_left: number | null; reply_text: string; replied_at: string | null;
  attachments: { index: number; name: string; size: number; sha256: string; added_at: string }[]; shared: boolean; owner_id: number | null; owner: string; mine?: boolean;
  history: { at: string; by_name: string; what: string }[];
};
const DAYS = { one: "يوم", two: "يومان", few: "أيام", many: "يومًا" };
const PILL: Record<string, string> = { submitted: "p-n", waiting: "p-ac", partial: "p-warn", answered: "p-ok", refused: "p-bad", late: "p-bad" };

/** ما بقي من المهلة بكلمات: «بقي 3 أيام»، «تنتهي اليوم»، «متأخر 4 أيام». */
export function leftText(r: Pick<Req, "days_left" | "status">): string {
  if (r.days_left === null) return "";
  if (r.days_left < 0) return `متأخر ${countAr(-r.days_left, DAYS)}`;
  if (r.days_left === 0) return "تنتهي المهلة اليوم";
  return `بقي ${countAr(r.days_left, DAYS)}`;
}

const todayIso = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
const isoDay = (iso: string) => { const d = new Date(iso); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };

export function Foi() {
  const [params, setParams] = useSearchParams();
  const sel = Number(params.get("id")) || null;
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [adding, setAdding] = useState(false);
  const l = useLoad(() => api<{ requests: Req[]; counts: Record<string, number>; statuses: Record<string, string> }>(`/api/foi?status=${status}&q=${encodeURIComponent(q)}`), [status, q], { keep: true });
  const meta = useLoad(() => api<{ settings: { deadline_days: number; remind_days: number } }>("/api/foi/meta"), []);
  const d = l.data;
  const open = (id: number | null) => { const p = new URLSearchParams(params); if (id) p.set("id", String(id)); else p.delete("id"); setParams(p); };
  const selected = d?.requests.find((r) => r.id === sel) ?? null;
  return (
    <div className="desk-page">
      <section className="card" aria-labelledby="foi-h">
        <div className="desk-head">
          <h2 id="foi-h">طلبات الحصول على المعلومات</h2>
          <button className="btn sm pri" onClick={() => setAdding(!adding)} aria-expanded={adding}>طلب جديد</button>
          <ExportMenu href="/api/foi/export" formats={["xlsx", "docx", "print", "csv", "text"]} title="تقرير طلبات المعلومات" params={{ status }} />
        </div>
        <span className="mu">سجّل كل طلب تقدّمه لجهة رسمية، فيحسب البرنامج موعد الرد (المهلة القانونية {meta.data ? countAr(meta.data.settings.deadline_days, DAYS) : "30 يومًا"} افتراضيًا، وتعدّلها لكل طلب)، ويذكّرك قبل انتهائها بـ{meta.data ? countAr(meta.data.settings.remind_days, DAYS) : "5 أيام"} وحين تتأخر الجهة.</span>
        {adding && <RequestForm defaults={meta.data?.settings.deadline_days ?? 30} onCancel={() => setAdding(false)} onSaved={(r) => { setAdding(false); l.reload(); open(r.id); }} />}
        <div className="desk-filters">
          <input className="inp" type="search" aria-label="ابحث في الطلبات" placeholder="ابحث بالجهة أو الموضوع…" value={q} onChange={(e) => setQ(e.target.value)} />
          <select className="inp" aria-label="الحالة" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">كل الحالات</option>
            {d && Object.entries(d.statuses).map(([k, ar]) => <option key={k} value={k}>{ar}{d.counts[k] ? ` (${d.counts[k]})` : ""}</option>)}
          </select>
        </div>
        <LoadState l={l} what="الطلبات" />
        {d && !d.requests.length && <span className="mu">{status || q ? "لا طلبات بهذا الشرط." : "لا طلبات بعد. سجّل أول طلب بزر «طلب جديد»."}</span>}
        {d?.requests.map((r) => (
          <div key={r.id} className={`row clickable${sel === r.id ? " on" : ""}`} role="button" tabIndex={0} data-foi={r.id}
            onClick={() => open(sel === r.id ? null : r.id)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(sel === r.id ? null : r.id); } }}>
            <span className="f"><b>{r.subject}</b><span className="mu">{r.authority} · قُدّم {fmtDateAr(r.submitted_at)} · الموعد {fmtDateAr(r.due_at)}{r.owner && !r.shared ? "" : r.owner ? ` · ${r.owner}` : ""}</span></span>
            <span className={`pill ${PILL[r.status] ?? "p-n"}`}>{r.status_ar}</span>
            {r.days_left !== null && <span className={`mu${r.overdue ? " " : ""}`} style={{ fontSize: 13, color: r.overdue ? "var(--bad)" : undefined }}>{leftText(r)}</span>}
          </div>
        ))}
      </section>
      {selected && <RequestView key={selected.id} r={selected} statuses={d!.statuses} onChanged={() => l.reload()} onClose={() => open(null)} />}
    </div>
  );
}

function RequestForm({ initial, defaults, onCancel, onSaved }: { initial?: Req; defaults: number; onCancel: () => void; onSaved: (r: Req) => void }) {
  const [f, setF] = useState(() => initial
    ? { authority: initial.authority, subject: initial.subject, details: initial.details, reference: initial.reference, submitted_at: isoDay(initial.submitted_at), deadline_days: initial.deadline_days, shared: initial.shared }
    : { authority: "", subject: "", details: "", reference: "", submitted_at: todayIso(), deadline_days: defaults, shared: false });
  const [err, setErr] = useState("");
  const [busy, submit] = useSubmit();
  useEffect(() => { if (!initial) setF((x) => ({ ...x, deadline_days: defaults })); }, [defaults, initial]);
  const due = f.submitted_at ? new Date(new Date(`${f.submitted_at}T00:00:00`).getTime() + Number(f.deadline_days || 0) * 86400000) : null;
  return (
    <form className="desk-form" aria-label={initial ? "تعديل الطلب" : "طلب جديد"} onSubmit={(e) => { e.preventDefault(); submit(async () => {
      setErr("");
      try { onSaved(await api<Req>(initial ? `/api/foi/${initial.id}` : "/api/foi", { method: initial ? "PUT" : "POST", body: { ...f, deadline_days: Number(f.deadline_days) } })); }
      catch (x) { setErr((x as Error).message); }
    }); }}>
      <div className="two">
        <label className="fld">الجهة<input className="inp" required value={f.authority} onChange={(e) => setF({ ...f, authority: e.target.value })} placeholder="وزارة الصحة" /></label>
        <label className="fld">الموضوع<input className="inp" required value={f.subject} onChange={(e) => setF({ ...f, subject: e.target.value })} placeholder="عقود شراء الأدوية لعام 2025" /></label>
        <DateField label="تاريخ التقديم" value={f.submitted_at} max={todayIso()} onChange={(v) => setF({ ...f, submitted_at: v })} required />
        <label className="fld">المهلة القانونية (أيام)<input className="inp" type="number" min={1} max={365} value={f.deadline_days} onChange={(e) => setF({ ...f, deadline_days: Number(e.target.value) })} /></label>
        <label className="fld">رقم الطلب لدى الجهة (اختياري)<input className="inp" value={f.reference} onChange={(e) => setF({ ...f, reference: e.target.value })} /></label>
      </div>
      {due && !isNaN(due.getTime()) && <span className="mu">موعد الرد: {fmtDateAr(due)}</span>}
      <label className="fld">نص الطلب أو تفاصيله<textarea className="inp" rows={3} value={f.details} onChange={(e) => setF({ ...f, details: e.target.value })} /></label>
      <label style={{ display: "flex", gap: 8, alignItems: "center" }}><input type="checkbox" checked={f.shared} onChange={(e) => setF({ ...f, shared: e.target.checked })} />يراه زملائي في الفريق ويتابعونه معي</label>
      {err && <div className="msg err" role="alert">{err}</div>}
      <div style={{ display: "flex", gap: 8 }}>
        <button className="btn pri" disabled={busy}>{busy ? "يُحفظ…" : initial ? "حفظ" : "سجّل الطلب"}</button>
        <button type="button" className="btn" onClick={onCancel}>إلغاء</button>
      </div>
    </form>
  );
}

function RequestView({ r, statuses, onChanged, onClose }: { r: Req; statuses: Record<string, string>; onChanged: () => void; onClose: () => void }) {
  const can = useCan();
  const [editing, setEditing] = useState(false);
  const [st, setSt] = useState({ status: r.status === "late" ? "waiting" : r.status, reply_text: r.reply_text, replied_at: r.replied_at ? isoDay(r.replied_at) : todayIso() });
  const [msg, setMsg] = useState<{ k: string; t: string } | null>(null);
  const [busy, submit] = useSubmit();
  const run = (fn: () => Promise<unknown>, ok: string) => submit(async () => {
    setMsg(null);
    try { await fn(); onChanged(); setMsg({ k: "ok", t: ok }); } catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  });
  const replied = ["partial", "answered", "refused"].includes(st.status);
  return (
    <section className="card" aria-labelledby="fr-h" data-foi-view={r.id}>
      <div className="desk-head">
        <h2 id="fr-h">{r.subject}</h2>
        <span className={`pill ${PILL[r.status] ?? "p-n"}`}>{r.status_ar}</span>
        {r.mine !== false && <button className="btn sm" onClick={() => setEditing(!editing)} aria-expanded={editing}>تعديل</button>}
        <button className="btn sm" onClick={onClose}>✕ إغلاق</button>
      </div>
      {r.mine === false && <span className="mu" role="note" data-foi-colleague>طلب مشترك من زميلك: تستطيع تحديث الحالة والرد وإضافة المرفقات. أما الجهة والموضوع والتواريخ والمهلة والمشاركة فيعدّلها صاحب الطلب وحده.</span>}
      {editing && r.mine !== false ? <RequestForm initial={r} defaults={r.deadline_days} onCancel={() => setEditing(false)} onSaved={() => { setEditing(false); onChanged(); setMsg({ k: "ok", t: "حُفظ الطلب." }); }} /> : (
        <dl className="kv">
          <dt>الجهة</dt><dd>{r.authority}</dd>
          <dt>قُدّم في</dt><dd>{fmtDateAr(r.submitted_at)}</dd>
          <dt>المهلة</dt><dd>{countAr(r.deadline_days, DAYS)} · الموعد {fmtDateAr(r.due_at)} {r.days_left !== null && <b style={{ color: r.overdue ? "var(--bad)" : undefined }}>({leftText(r)})</b>}</dd>
          {r.reference && <><dt>رقم الطلب</dt><dd>{r.reference}</dd></>}
          {r.details && <><dt>التفاصيل</dt><dd style={{ whiteSpace: "pre-wrap" }}>{r.details}</dd></>}
          {r.replied_at && <><dt>رُدّ في</dt><dd>{fmtDateAr(r.replied_at)}</dd></>}
          {r.reply_text && <><dt>الرد</dt><dd style={{ whiteSpace: "pre-wrap" }}>{r.reply_text}</dd></>}
        </dl>
      )}
      {msg && <div className={`msg ${msg.k}`} role={msg.k === "err" ? "alert" : "status"}>{msg.t}</div>}
      <form className="desk-form" aria-label="الحالة والرد" onSubmit={(e) => { e.preventDefault(); run(() => api(`/api/foi/${r.id}/status`, { method: "POST", body: { ...st, replied_at: replied ? st.replied_at : null } }), "حُفظت الحالة."); }}>
        <h3>الحالة والرد</h3>
        <div className="two">
          <label className="fld">الحالة<select className="inp" aria-label="الحالة" value={st.status} onChange={(e) => setSt({ ...st, status: e.target.value })}>
            {Object.entries(statuses).filter(([k]) => k !== "late").map(([k, ar]) => <option key={k} value={k}>{ar}</option>)}</select></label>
          {replied && <DateField label="تاريخ الرد" value={st.replied_at} max={todayIso()} onChange={(v) => setSt({ ...st, replied_at: v })} />}
        </div>
        <span className="mu" style={{ fontSize: 13 }}>«متأخر» لا تُختار: يضعها البرنامج حين يفوت الموعد دون رد.</span>
        <label className="fld">نص الرد أو ملخصه<textarea className="inp" rows={3} value={st.reply_text} onChange={(e) => setSt({ ...st, reply_text: e.target.value })} /></label>
        <button className="btn sm pri" style={{ alignSelf: "flex-start" }} disabled={busy}>{busy ? "يُحفظ…" : "حفظ الحالة"}</button>
      </form>
      <section aria-labelledby="fa-h" style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <h3 id="fa-h">المرفقات</h3>
        {!r.attachments.length && <span className="mu">لا مرفقات. أرفق رد الجهة أو نسخة الطلب.</span>}
        {r.attachments.map((a) => (
          <div key={a.index} className="row"><span className="f">{a.name} <span className="mu">· {sizeAr(a.size)} · {fmtDateTimeAr(a.added_at)}</span></span>
            <a className="btn sm" href={`/api/foi/${r.id}/attachments/${a.index}`} download>تنزيل</a></div>
        ))}
        <DropZone accept="" title="اسحب ملف الرد أو المرفق إلى هنا" limits="حتى 50 ميغابايت" busy={busy}
          onFiles={(fs) => run(async () => { const fd = new FormData(); fd.append("file", fs[0]); await apiForm(`/api/foi/${r.id}/attachments`, fd); }, "أُرفق الملف وحُفظ في مجلد «طلبات المعلومات».")} />
      </section>
      {!!r.history.length && <details><summary className="mu">سجل الطلب</summary>
        {r.history.slice().reverse().map((h, i) => <div key={i} className="row"><span className="f">{h.what}<span className="mu"> · {fmtDateTimeAr(h.at)}{h.by_name && ` · ${h.by_name}`}</span></span></div>)}
      </details>}
      {can("foi.use") && r.owner && <span className="mu" style={{ fontSize: 13 }}>صاحب الطلب: {r.owner}</span>}
    </section>
  );
}
