// «ملاحظات داخلية» و«الاعتراضات على الحكم» في بطاقة الشائعة (J2، 24 ديسمبر).
// الملاحظات لا تُصدَّر أبدًا، و@الاسم يصل تنبيهًا إلى صاحبه. الاعتراض: من ومتى وبأي قناة، والمهلة، والنتيجة.
import { useEffect, useState } from "react";
import { api } from "../../api";
import { fmtDateAr, fmtDateTimeAr } from "../../lib/i18n";
import { useCan } from "../../session";
import { useSubmit } from "../../ui/LoadState";

type Note = { id: number; body: string; kind: string; author: string; mentions: string[]; at: string };

export function NotesPanel({ cid }: { cid: number }) {
  const [notes, setNotes] = useState<Note[] | null>(null);
  const [body, setBody] = useState("");
  const [err, setErr] = useState("");
  const [busy, submit] = useSubmit();
  useEffect(() => { api<{ notes: Note[] }>(`/api/claims/${cid}/notes`).then((r) => setNotes(r.notes)).catch(() => setNotes(null)); }, [cid]);
  if (notes === null) return null;
  const send = (request_evidence: boolean) => submit(async () => {
    setErr("");
    try { const r = await api<{ notes: Note[] }>(`/api/claims/${cid}/notes`, { method: "POST", body: { body, request_evidence } }); setNotes(r.notes); setBody(""); }
    catch (x) { setErr((x as Error).message); }
  });
  return (
    <section className="card" aria-label="ملاحظات داخلية" data-claim-notes>
      <h2>ملاحظات داخلية</h2>
      <span className="mu" style={{ fontSize: 13 }}>نقاش الفريق على الشائعة نفسها. لا تخرج في أي تصدير أو نص عام، وتبقى في السجل. اكتب @الاسم ليصل تنبيه إلى زميلك.</span>
      {!notes.length && <span className="mu">لا ملاحظات بعد.</span>}
      {notes.map((n) => (
        <div key={n.id} className="row" style={{ alignItems: "flex-start" }} data-note={n.id}>
          <span className="f" dir="auto"><b>{n.author || "—"}</b>{n.kind === "evidence_request" && <span className="pill p-warn" style={{ marginInlineStart: 6 }}>طلب دليل إضافي</span>}
            <br />{n.body}<br /><span className="mu" style={{ fontSize: 12 }}>{fmtDateTimeAr(n.at)}{n.mentions.length ? ` · إلى ${n.mentions.join("، ")}` : ""}</span></span>
        </div>
      ))}
      <textarea className="inp" rows={2} value={body} onChange={(e) => setBody(e.target.value)} aria-label="ملاحظة داخلية" placeholder="مثلًا: @سارة هل اتصلتِ بالوزارة؟" />
      {err && <div className="msg err" role="alert">{err}</div>}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <button type="button" className="btn sm pri" disabled={busy || body.trim().length < 2} onClick={() => send(false)}>أضف الملاحظة</button>
        <button type="button" className="btn sm" disabled={busy || body.trim().length < 2} onClick={() => send(true)}
          title="يعود الطلب إلى كاتب الحكم المقترح دون رفضه رسميًا">اطلب دليلًا إضافيًا</button>
      </div>
    </section>
  );
}

type Appeal = { id: number; complainant: string; contact: string; channel: string; text: string; received_at: string; due_at: string | null; overdue: boolean;
  status: string; status_ar: string; outcome: string; legal: boolean; decided_by: string; decided_at: string | null };

export function AppealsPanel({ cid, onUpheld }: { cid: number; onUpheld?: () => void }) {
  const can = useCan();
  const [d, setD] = useState<{ appeals: Appeal[]; channels: string[]; days: number } | null>(null);
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ complainant: "", contact: "", channel: "", text: "", legal: false });
  const [decide, setDecide] = useState<Record<number, string>>({});
  const [msg, setMsg] = useState<{ k: string; t: string } | null>(null);
  const [busy, submit] = useSubmit();
  const load = () => api<typeof d>(`/api/claims/${cid}/appeals`).then(setD).catch(() => setD(null));
  useEffect(() => { load(); }, [cid]);  // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return null;
  const add = () => submit(async () => {
    setMsg(null);
    try { await api(`/api/claims/${cid}/appeals`, { method: "POST", body: f }); setOpen(false); setF({ complainant: "", contact: "", channel: "", text: "", legal: false }); await load(); setMsg({ k: "ok", t: "سُجّل الاعتراض، وموعد الرد ظاهر عليه." }); }
    catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  });
  const rule = (a: Appeal, outcome: string) => submit(async () => {
    setMsg(null);
    try {
      const r = await api<{ message?: string }>(`/api/appeals/${a.id}`, { method: "PUT", body: { outcome, note: decide[a.id] ?? "" } });
      await load(); setMsg({ k: "ok", t: r.message ?? "رُفض الاعتراض، وحُفظ السبب ليُرد به على صاحبه." });
      if (outcome === "upheld") onUpheld?.();
    } catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  });
  return (
    <section className="card" aria-label="الاعتراضات على الحكم" data-claim-appeals>
      <h2>الاعتراضات على الحكم</h2>
      <span className="mu" style={{ fontSize: 13 }}>من اعترض أو طلب تصحيحًا، ومتى، وبأي قناة. نرد خلال {d.days} أيام كما في صفحة الشفافية. «مقبول» يفتح تصحيح الحكم، و«مرفوض» بسبب مكتوب.</span>
      {!d.appeals.length && <span className="mu">لا اعتراضات على هذه الشائعة.</span>}
      {d.appeals.map((a) => (
        <div key={a.id} className="row" style={{ alignItems: "flex-start", flexWrap: "wrap" }} data-appeal={a.id}>
          <span className="f" dir="auto"><b>{a.complainant || "صاحب الاعتراض"}</b>{a.channel ? ` · ${a.channel}` : ""}{a.legal && <span className="pill p-bad" style={{ marginInlineStart: 6 }}>إنذار أو شكوى قانونية</span>}
            <br />{a.text}<br />
            <span className="mu" style={{ fontSize: 12 }}>وصل {fmtDateAr(a.received_at)}{a.due_at ? ` · الرد قبل ${fmtDateAr(a.due_at)}` : ""}{a.contact ? ` · وسيلة الرد: ${a.contact}` : ""}
              {a.outcome ? ` · القرار: ${a.outcome}` : ""}{a.decided_by ? ` (${a.decided_by})` : ""}</span></span>
          <span className={`pill ${a.status === "open" ? (a.overdue ? "p-bad" : "p-warn") : a.status === "upheld" ? "p-ok" : "p-n"}`}>{a.overdue ? "تجاوز المهلة" : a.status_ar}</span>
          {a.status === "open" && can("verdicts.approve") && (
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", width: "100%" }}>
              <input className="inp" style={{ flex: "1 1 220px" }} value={decide[a.id] ?? ""} onChange={(e) => setDecide({ ...decide, [a.id]: e.target.value })}
                aria-label="قرار الاعتراض أو سببه" placeholder="القرار وسببه (يلزم عند الرفض)" />
              <button type="button" className="btn sm pri" disabled={busy} onClick={() => rule(a, "upheld")}>اقبله وصحّح الحكم</button>
              <button type="button" className="btn sm" disabled={busy || (decide[a.id] ?? "").trim().length < 5} onClick={() => rule(a, "rejected")}>ارفضه بسبب</button>
            </div>
          )}
        </div>
      ))}
      {msg && <div className={`msg ${msg.k}`} role="status">{msg.t}</div>}
      {!open ? <div><button type="button" className="btn sm" onClick={() => setOpen(true)}>سجّل اعتراضًا</button></div> : (
        <form className="desk-form" onSubmit={(e) => { e.preventDefault(); add(); }}>
          <div className="two">
            <label className="fld">صاحب الاعتراض<input className="inp" value={f.complainant} onChange={(e) => setF({ ...f, complainant: e.target.value })} placeholder="الاسم أو الصفة (مكتب محامٍ، قارئ…)" /></label>
            <label className="fld">القناة<select className="inp" value={f.channel} onChange={(e) => setF({ ...f, channel: e.target.value })}><option value="">اختر…</option>{d.channels.map((c) => <option key={c}>{c}</option>)}</select></label>
            <label className="fld">وسيلة الرد (اختياري)<input className="inp" value={f.contact} onChange={(e) => setF({ ...f, contact: e.target.value })} placeholder="بريد أو هاتف؛ يراه المحرّرون فقط" /></label>
          </div>
          <label className="fld">نص الاعتراض أو ملخصه<textarea className="inp" rows={3} required value={f.text} onChange={(e) => setF({ ...f, text: e.target.value })} /></label>
          <label className="chk"><input type="checkbox" checked={f.legal} onChange={(e) => setF({ ...f, legal: e.target.checked })} />إنذار أو شكوى قانونية</label>
          <div style={{ display: "flex", gap: 8 }}>
            <button className="btn sm pri" disabled={busy || f.text.trim().length < 5}>سجّل الاعتراض</button>
            <button type="button" className="btn sm" onClick={() => setOpen(false)}>إلغاء</button>
          </div>
        </form>
      )}
    </section>
  );
}
