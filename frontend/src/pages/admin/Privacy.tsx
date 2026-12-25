// «حماية البيانات الشخصية»: طلبات أصحاب البيانات، مدد الاحتفاظ (معاينة ثم تنفيذ بضغطة)، خطة التسرّب بساعتيها،
// مسؤول حماية البيانات، وسجل أنشطة المعالجة. أدوات تنظيم لا رأي قانوني: تحتاج مراجعة محامٍ.
import { askConfirm } from "../../ui/confirm";
import { useState } from "react";
import { api } from "../../api";
import { ExportMenu } from "../../components/ExportMenu";
import { W, agoCount, countAr, fmtDateAr, fmtDateTimeAr } from "../../lib/i18n";
import { LoadState, useLoad, useSubmit } from "../../ui/LoadState";
import { PrivacyPrecision, SendersAdmin } from "./PrivacyOut";

type Req = { id: number; code: string; kind: string; kind_ar: string; subject_name: string; subject_contact: string; identifiers: string[];
  received_at: string; due_at: string; status: string; status_ar: string; log: { at: string; text: string }[]; days_left: number; late: boolean };
type Ret = { key: string; label: string; action: string; days: number | null; due: number };
type Breach = { id: number; title: string; discovered_at: string; status: string; clocks: { hours: number; deadline: string; left_hours: number; met: boolean; late: boolean }[];
  steps: { key: string; text: string; within_hours: number | null; done: boolean; done_at: string | null }[] };
type Overview = { disclaimer: string; config: { dpo_name: string; dpo_contact: string; dsr_days: number }; kinds: Record<string, string>;
  statuses: Record<string, string>; requests: Req[]; retention: Ret[]; breaches: Breach[] };
type Found = { key: string; label: string; count: number; rows: string[]; note?: string };

const DAYS = { one: "يوم", two: "يومان", few: "أيام", many: "يومًا", zero: "" };

export function Privacy() {
  const l = useLoad(() => api<Overview>("/api/pdpl"), []);
  const d = l.data;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }} data-privacy>
      <div className="msg warn" role="note">{d?.disclaimer ?? "أدوات تنظيمية لا رأي قانوني؛ تحتاج مراجعة محامٍ."}</div>
      <LoadState l={l} what="حماية البيانات" />
      {d && <>
        <SendersAdmin />
        <PrivacyPrecision />
        <Requests d={d} reload={l.reload} />
        <Retention rows={d.retention} reload={l.reload} />
        <Breaches rows={d.breaches} reload={l.reload} />
        <Dpo cfg={d.config} reload={l.reload} />
      </>}
    </div>
  );
}

function Requests({ d, reload }: { d: Overview; reload: () => unknown }) {
  const [f, setF] = useState({ kind: "access", subject_name: "", subject_contact: "", identifiers: "", details: "" });
  const [err, setErr] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  const [busy, run] = useSubmit();
  const add = (e: React.FormEvent) => {
    e.preventDefault(); setErr("");
    run(async () => {
      try {
        await api("/api/pdpl/requests", { method: "POST", body: { ...f, identifiers: f.identifiers.split(/[،,\n]/).map((x) => x.trim()).filter(Boolean) } });
        setF({ kind: "access", subject_name: "", subject_contact: "", identifiers: "", details: "" }); reload();
      } catch (x) { setErr((x as Error).message); }
    });
  };
  return (
    <section className="card" aria-labelledby="dsr-h">
      <h2 id="dsr-h" data-hint="كل طلب من شخص يريد الاطلاع على بياناته أو تصحيحها أو محوها أو الاعتراض على معالجتها، بموعد الرد">طلبات أصحاب البيانات</h2>
      <form onSubmit={add} style={{ display: "grid", gap: 8, gridTemplateColumns: "repeat(auto-fit,minmax(200px,1fr))" }}>
        <label className="fld">نوع الطلب<select className="inp" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
          {Object.entries(d.kinds).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        <label className="fld">صاحب الطلب<input className="inp" required minLength={2} value={f.subject_name} onChange={(e) => setF({ ...f, subject_name: e.target.value })} /></label>
        <label className="fld">وسيلة التواصل معه<input className="inp" value={f.subject_contact} onChange={(e) => setF({ ...f, subject_contact: e.target.value })} /></label>
        <label className="fld">يُبحث أيضًا بـ (أسماء أخرى، رقم، بريد)<input className="inp" value={f.identifiers} placeholder="افصل بفاصلة" onChange={(e) => setF({ ...f, identifiers: e.target.value })} /></label>
        <label className="fld" style={{ gridColumn: "1/-1" }}>ماذا يطلب<textarea className="inp" rows={2} value={f.details} onChange={(e) => setF({ ...f, details: e.target.value })} /></label>
        <div><button className="btn pri" disabled={busy}>سجّل الطلب</button> <span className="mu">الموعد: {countAr(d.config.dsr_days, DAYS)} من وصوله.</span></div>
      </form>
      {err && <div className="msg err" role="alert">{err}</div>}
      {!d.requests.length && <span className="mu">لا طلبات بعد.</span>}
      {d.requests.map((r) => (
        <div key={r.id} className="row" style={{ flexWrap: "wrap" }}>
          <span className="f"><b>{r.code}</b> · {r.kind_ar} · {r.subject_name}<span className="mu"> · وصل {fmtDateAr(r.received_at)} · الموعد {fmtDateAr(r.due_at)}</span></span>
          <span className={`pill ${r.late ? "p-bad" : r.status === "done" ? "p-ok" : "p-warn"}`}>{r.late ? "فات الموعد" : r.status_ar}</span>
          <button className="btn sm" onClick={() => setOpen(open === r.id ? null : r.id)} aria-expanded={open === r.id}>{open === r.id ? "أغلق" : "افتح"}</button>
          {open === r.id && <RequestDetail r={r} statuses={d.statuses} reload={reload} />}
        </div>
      ))}
    </section>
  );
}

function RequestDetail({ r, statuses, reload }: { r: Req; statuses: Record<string, string>; reload: () => unknown }) {
  const [found, setFound] = useState<Found[] | null>(null);
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");
  const [busy, run] = useSubmit();
  const upd = (status?: string) => run(async () => {
    setErr("");
    try { await api(`/api/pdpl/requests/${r.id}`, { method: "PATCH", body: { status, note } }); setNote(""); reload(); } catch (x) { setErr((x as Error).message); }
  });
  return (
    <div className="card" style={{ flexBasis: "100%", background: "var(--sf2)" }}>
      <div className="row" style={{ flexWrap: "wrap", gap: 8 }}>
        <button className="btn sm" onClick={() => api<{ found: Found[] }>(`/api/pdpl/requests/${r.id}/find`).then((x) => setFound(x.found))}>ابحث عن بياناته</button>
        <ExportMenu href={`/api/pdpl/requests/${r.id}/export`} title={`بيانات ${r.subject_name}`} label="صدّر بياناته (Word)" formats={["docx", "print", "text"]} />
      </div>
      {found && found.map((s) => (
        <div key={s.key} className="row"><span className="f"><b>{s.label}</b>: {s.count ? s.rows.slice(0, 5).join(" · ") : (s.note || "لا شيء")}{s.count > 5 ? " …" : ""}</span><span className="pill p-n">{s.count}</span></div>
      ))}
      <ul className="mu" style={{ margin: 0 }}>{r.log.map((x, i) => <li key={i}>{fmtDateTimeAr(x.at)}: {x.text}</li>)}</ul>
      <label className="fld">ملاحظة أو سبب<input className="inp" value={note} onChange={(e) => setNote(e.target.value)} /></label>
      <div className="row" style={{ flexWrap: "wrap", gap: 6 }}>
        {Object.entries(statuses).filter(([k]) => k !== "open").map(([k, v]) => <button key={k} className="btn sm" disabled={busy} onClick={() => upd(k)}>{v}</button>)}
        <button className="btn sm" disabled={busy || !note.trim()} onClick={() => upd()}>أضف الملاحظة</button>
      </div>
      {err && <div className="msg err" role="alert">{err}</div>}
    </div>
  );
}

function Retention({ rows, reload }: { rows: Ret[]; reload: () => unknown }) {
  const [vals, setVals] = useState<Record<string, string>>(() => Object.fromEntries(rows.map((r) => [r.key, r.days ? String(r.days) : ""])));
  const [msg, setMsg] = useState<{ k: string; t: string } | null>(null);
  const [busy, run] = useSubmit();
  const save = () => run(async () => {
    try {
      await api("/api/pdpl/retention", { method: "PUT", body: { values: Object.fromEntries(Object.entries(vals).map(([k, v]) => [k, v ? Number(v) : null])) } });
      setMsg({ k: "ok", t: "حُفظت المدد. لم يُمحَ شيء؛ المعاينة أدناه." }); reload();
    } catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  });
  const exec = async (r: Ret) => {
    if (!(await askConfirm({ title: "تنفيذ مدة الاحتفاظ", message: `${r.label}: ${r.action}. سيُطبَّق على ${r.due}. لا يُتراجع عنه.`, ok: "نفّذ الآن", danger: true, typeToConfirm: "نفّذ" }))) return;
    const c = "نفّذ";
    run(async () => {
      try { const x = await api<{ rows: number }>(`/api/pdpl/retention/${r.key}/run`, { method: "POST", body: { confirm: c } }); setMsg({ k: "ok", t: `نُفّذ على ${x.rows}.` }); reload(); }
      catch (e) { setMsg({ k: "err", t: (e as Error).message }); }
    });
  };
  return (
    <section className="card" aria-labelledby="ret-h">
      <h2 id="ret-h" data-hint="كم يومًا تُحفظ كل بيانات شخصية. البرنامج يعرض ما تجاوز المدة ولا يمحو شيئًا إلا بضغطتك">مدد الاحتفاظ</h2>
      {rows.map((r) => (
        <div key={r.key} className="row" style={{ flexWrap: "wrap" }}>
          <span className="f"><b>{r.label}</b><span className="mu"> · {r.action}</span></span>
          <input className="inp" style={{ width: 110 }} type="number" min={30} max={3650} placeholder="دون حد" aria-label={`مدة ${r.label} بالأيام`}
            value={vals[r.key] ?? ""} onChange={(e) => setVals({ ...vals, [r.key]: e.target.value })} />
          <span className="mu">يومًا</span>
          <span className={`pill ${r.due ? "p-warn" : "p-n"}`}>{r.days ? `تجاوز المدة: ${r.due}` : "دون حد"}</span>
          {r.days && r.due > 0 && <button className="btn sm" disabled={busy} onClick={() => exec(r)}>نفّذ الآن</button>}
        </div>
      ))}
      <div><button className="btn pri" disabled={busy} onClick={save}>احفظ المدد</button></div>
      {msg && <div className={`msg ${msg.k}`} role="status">{msg.t}</div>}
    </section>
  );
}

function Breaches({ rows, reload }: { rows: Breach[]; reload: () => unknown }) {
  const [title, setTitle] = useState("");
  const [err, setErr] = useState("");
  const [busy, run] = useSubmit();
  const add = (e: React.FormEvent) => {
    e.preventDefault();
    run(async () => { try { await api("/api/pdpl/breaches", { method: "POST", body: { title } }); setTitle(""); reload(); } catch (x) { setErr((x as Error).message); } });
  };
  const tick = (b: Breach, step: string, done: boolean) => run(async () => { await api(`/api/pdpl/breaches/${b.id}/step`, { method: "POST", body: { step, done } }); reload(); });
  return (
    <section className="card" aria-labelledby="br-h">
      <h2 id="br-h" data-hint="إن تسرّبت بيانات شخصية: سجّل الحادثة فورًا، واتبع الخطوات قبل انتهاء ساعتي 24 و72">خطة التعامل مع التسرّب</h2>
      <form onSubmit={add} className="row" style={{ gap: 8 }}>
        <input className="inp" style={{ flex: 1 }} required minLength={3} placeholder="ماذا حدث؟ (مثلًا: فُقد حاسوب فيه دفتر المصادر)" value={title} onChange={(e) => setTitle(e.target.value)} aria-label="وصف الحادثة" />
        <button className="btn" disabled={busy}>سجّل حادثة الآن</button>
      </form>
      {err && <div className="msg err" role="alert">{err}</div>}
      {!rows.length && <span className="mu">لا حوادث مسجّلة.</span>}
      {rows.map((b) => (
        <div key={b.id} className="card" style={{ background: "var(--sf2)" }}>
          <b>{b.title}</b><span className="mu">اكتُشفت {fmtDateTimeAr(b.discovered_at)}</span>
          <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
            {b.clocks.map((c) => <span key={c.hours} className={`pill ${c.met ? "p-ok" : c.late ? "p-bad" : "p-warn"}`}>
              {countAr(c.hours, W.hour)}: {c.met ? "أُنجز" : c.late ? "فات الموعد" : `بقي ${countAr(Math.max(0, Math.round(c.left_hours)), { ...W.hour, zero: "أقل من ساعة" })}`}</span>)}
          </div>
          {b.steps.map((s, i) => (
            <label key={s.key} className="chk"><input type="checkbox" checked={s.done} disabled={busy} onChange={(e) => tick(b, s.key, e.target.checked)} />
              {i + 1}. {s.text}{s.within_hours ? ` (خلال ${agoCount(s.within_hours, W.hour)})` : ""}</label>
          ))}
        </div>
      ))}
    </section>
  );
}

function Dpo({ cfg, reload }: { cfg: Overview["config"]; reload: () => unknown }) {
  const [f, setF] = useState(cfg);
  const [msg, setMsg] = useState("");
  return (
    <section className="card" aria-labelledby="dpo-h">
      <h2 id="dpo-h">مسؤول حماية البيانات وسجل المعالجة</h2>
      <div style={{ display: "grid", gap: 8, gridTemplateColumns: "repeat(auto-fit,minmax(200px,1fr))" }}>
        <label className="fld">الاسم<input className="inp" value={f.dpo_name} onChange={(e) => setF({ ...f, dpo_name: e.target.value })} /></label>
        <label className="fld">وسيلة التواصل<input className="inp" value={f.dpo_contact} onChange={(e) => setF({ ...f, dpo_contact: e.target.value })} /></label>
        <label className="fld">مدة الرد على الطلبات (يومًا)<input className="inp" type="number" min={1} max={90} value={f.dsr_days} onChange={(e) => setF({ ...f, dsr_days: Number(e.target.value) })} /></label>
      </div>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <button className="btn pri" onClick={async () => { try { await api("/api/pdpl/config", { method: "PUT", body: f }); setMsg("حُفظ."); reload(); } catch (x) { setMsg((x as Error).message); } }}>احفظ</button>
        <ExportMenu href="/api/pdpl/records" title="سجل أنشطة المعالجة" label="سجل أنشطة المعالجة (Word)" formats={["docx", "print", "text"]} />
      </div>
      {msg && <span className="mu" role="status">{msg}</span>}
    </section>
  );
}
