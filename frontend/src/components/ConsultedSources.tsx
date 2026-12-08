// «استُشير في هذا الادّعاء»: المصادر البشرية من دفترك (وما شاركه زملاؤك معك) المرتبطة بالادّعاء.
// مصادر زملائك الخاصة لا تظهر هنا ولا يُعرف أنها موجودة.
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useCan } from "../session";
import { useSubmit } from "../ui/LoadState";
import { Stars } from "../pages/desk/Contacts";
import "../styles/desk.css";

type Linked = { contact_id: number; link_id: number; name: string; title: string; org: string; reliability: number | null; note: string; mine: boolean };

export function ConsultedSources({ claimId }: { claimId: number }) {
  const can = useCan();
  const allowed = can("contacts.use");
  const [rows, setRows] = useState<Linked[] | null>(null);
  const [adding, setAdding] = useState(false);
  const [book, setBook] = useState<{ id: number; name: string; org: string }[]>([]);
  const [pick, setPick] = useState("");
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");
  const [busy, submit] = useSubmit();
  const load = useCallback(() => api<Linked[]>(`/api/claims/${claimId}/contacts`).then(setRows).catch(() => setRows([])), [claimId]);
  useEffect(() => { if (allowed) load(); }, [load, allowed]);
  useEffect(() => {
    if (!adding) return;
    api<{ contacts: { id: number; name: string; org: string }[] }>("/api/contacts").then((d) => setBook(d.contacts)).catch(() => setBook([]));
  }, [adding]);
  if (!allowed || rows === null) return null;
  return (
    <section className="card" aria-labelledby={`cs-${claimId}`} data-consulted>
      <div className="desk-head">
        <h2 id={`cs-${claimId}`}>مصادر استُشيرت</h2>
        <button className="btn sm" onClick={() => setAdding(!adding)} aria-expanded={adding}>اربط مصدرًا من جهات اتصالك</button>
      </div>
      <span className="mu" style={{ fontSize: 13 }}>تظهر هنا مصادرك وما شاركه زملاؤك معك فقط؛ لا يراها غيرك.</span>
      {!rows.length && <span className="mu">لم تربط مصدرًا بشريًا بهذا الادّعاء.</span>}
      {rows.map((r) => (
        <div key={r.link_id} className="row">
          <span className="f"><Link to={`/contacts/${r.contact_id}`}><b>{r.name}</b></Link><span className="mu"> {[r.title, r.org].filter(Boolean).join(" · ")}</span>{r.note && <><br /><span>{r.note}</span></>}</span>
          <Stars n={r.reliability} />
        </div>
      ))}
      {adding && (
        <form className="desk-form" onSubmit={(e) => { e.preventDefault(); if (!pick) return; submit(async () => {
          setErr("");
          try { await api(`/api/contacts/${pick}/links`, { method: "POST", body: { kind: "claim", target_id: claimId, note } }); setPick(""); setNote(""); setAdding(false); await load(); }
          catch (x) { setErr((x as Error).message); }
        }); }}>
          {!book.length ? <span className="mu">لا جهات اتصال لديك بعد. أضف المصدر أولًا من <Link to="/contacts">جهات الاتصال</Link>.</span> : <>
            <label className="fld">المصدر<select className="inp" value={pick} onChange={(e) => setPick(e.target.value)} required>
              <option value="">اختر…</option>{book.map((b) => <option key={b.id} value={b.id}>{b.name}{b.org ? ` — ${b.org}` : ""}</option>)}</select></label>
            <label className="fld">ماذا قال (اختياري)<input className="inp" value={note} onChange={(e) => setNote(e.target.value)} /></label>
            <button className="btn sm pri" style={{ alignSelf: "flex-start" }} disabled={busy || !pick}>اربط</button>
          </>}
          {err && <div className="msg err" role="alert">{err}</div>}
        </form>
      )}
    </section>
  );
}
