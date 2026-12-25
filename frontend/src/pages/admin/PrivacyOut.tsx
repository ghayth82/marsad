// «الإدارة ← حماية البيانات الشخصية»: أرقام مرسلي واتساب (الحفظ ومن يراها، قرار غيث D2) وطريقة الرد على المبلّغين (D1).
// المدير يملك القرار كله؛ كل إظهار لرقم يُكتب في سجل العمليات.
import { useEffect, useState } from "react";
import { ApiError, api } from "../../api";
import { fmtDateAr } from "../../lib/i18n";

type Grant = { id: number; subject: string; subject_id: number; name: string; expires_at: string | null; expired: boolean };
type S = { store: string; view: string; stores: Record<string, string>; views: Record<string, string>; permission: string;
  grants: Grant[]; counts: { total: number; encrypted: number }; note: string };
type D = { senders: S; tips: { mode: string; modes: Record<string, string> } };

export function SendersAdmin() {
  const [d, setD] = useState<D | null>(null);
  const [ask, setAsk] = useState<{ store: string; text: string } | null>(null);
  const [m, setM] = useState<{ k: string; t: string } | null>(null);
  const [people, setPeople] = useState<{ id: number; name: string }[]>([]);
  const [roles, setRoles] = useState<{ id: number; name: string }[]>([]);
  const [g, setG] = useState({ subject: "user", subject_id: "", expires_at: "" });
  const load = () => api<D>("/api/admin/privacy").then(setD).catch(() => setD(null));
  useEffect(() => {
    load();
    api<{ id: number; full_name: string; email: string }[]>("/api/admin/users").then((u) => setPeople(u.map((x) => ({ id: x.id, name: x.full_name || x.email })))).catch(() => undefined);
    api<{ id: number; name_ar: string }[]>("/api/admin/roles").then((r) => setRoles(r.map((x) => ({ id: x.id, name: x.name_ar })))).catch(() => undefined);
  }, []);
  if (!d) return null;
  const s = d.senders;
  const put = async (body: { store?: string; view?: string; delete_existing?: boolean }, ok: string) => {
    setM(null);
    const before = d;
    setD({ ...d, senders: { ...s, ...(body.store ? { store: body.store } : {}), ...(body.view ? { view: body.view } : {}) } });  // يظهر الاختيار فورًا
    try { await api("/api/admin/privacy/senders", { method: "PUT", body }); setAsk(null); setM({ k: "ok", t: ok }); load(); }
    catch (e) {
      setD(before);
      if (e instanceof ApiError && e.status === 409 && body.store) { setAsk({ store: body.store, text: e.message }); return; }
      setM({ k: "err", t: (e as Error).message });
    }
  };
  return (
    <section className="card" aria-labelledby="senders-h" data-senders-admin>
      <h2 id="senders-h">أرقام مرسلي رسائل واتساب الملصوقة</h2>
      <span className="mu">حين يلصق الصحفي رسالة واتساب، يُستبدل رقم مرسلها في الشائعة بـ«المرسل 1». هنا تختار هل يُحفظ الرقم، ومن يراه.
        المحفوظ الآن: {s.counts.total} (منها {s.counts.encrypted} مشفّر).</span>
      <fieldset className="fld" style={{ border: 0, padding: 0 }}>
        <legend>طريقة الحفظ (تسري من لحظة تغييرها)</legend>
        {Object.entries(s.stores).map(([k, v]) => (
          <label key={k} className="chk"><input type="radio" name="sender-store" checked={s.store === k} onChange={() => put({ store: k }, `صار الحفظ: ${v}.`)} />{v}</label>
        ))}
      </fieldset>
      {ask && <div className="msg warn" role="alertdialog" aria-label="الأرقام المحفوظة من قبل">
        <span>{ask.text}</span>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          <button type="button" className="btn sm danger" onClick={() => put({ store: ask.store, delete_existing: true }, "حُذفت الأرقام المحفوظة من قبل.")}>احذفها الآن</button>
          <button type="button" className="btn sm" onClick={() => put({ store: ask.store, delete_existing: false }, "تبقى المحفوظة حتى تنتهي مدة الاحتفاظ («مدد الاحتفاظ» أدناه).")}>أبقِها حتى تنتهي مدة الاحتفاظ</button>
          <button type="button" className="btn sm" onClick={() => setAsk(null)}>إلغاء</button>
        </div>
      </div>}
      <fieldset className="fld" style={{ border: 0, padding: 0 }}>
        <legend>من يرى الرقم المحفوظ (يسري فورًا على كل المحفوظ، قبل التغيير وبعده)</legend>
        {Object.entries(s.views).map(([k, v]) => (
          <label key={k} className="chk"><input type="radio" name="sender-view" checked={s.view === k} onChange={() => put({ view: k }, `صار من يرى الأرقام: ${v}.`)} />{v}</label>
        ))}
      </fieldset>
      <h3 style={{ margin: "6px 0 0", fontSize: 15 }}>صلاحية خاصة: «{s.permission}»</h3>
      <span className="mu">امنحها لشخص بعينه أو لدور، بمدة إن شئت. تظهر بجانب المرسل زرّ «أظهر الرقم»، وكل ضغطة تُسجَّل.</span>
      {s.grants.map((x) => (
        <div key={x.id} className="row">
          <span className="f">{x.subject === "user" ? "شخص" : "دور"}: <b>{x.name}</b> · {x.expires_at ? `حتى ${fmtDateAr(x.expires_at)}` : "دون انتهاء"}{x.expired ? " (انتهت)" : ""}</span>
          <button type="button" className="btn sm" onClick={async () => { await api(`/api/admin/privacy/senders/grants/${x.id}`, { method: "DELETE" }); load(); }}>اسحبها</button>
        </div>
      ))}
      <form style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "flex-end" }} onSubmit={async (e) => {
        e.preventDefault(); setM(null);
        try { await api("/api/admin/privacy/senders/grants", { method: "POST", body: { subject: g.subject, subject_id: Number(g.subject_id), expires_at: g.expires_at || null } }); setG({ ...g, subject_id: "", expires_at: "" }); load(); setM({ k: "ok", t: "مُنحت الصلاحية." }); }
        catch (x) { setM({ k: "err", t: (x as Error).message }); }
      }}>
        <label className="fld">لمن<select className="inp" value={g.subject} onChange={(e) => setG({ ...g, subject: e.target.value, subject_id: "" })}><option value="user">شخص</option><option value="role">دور</option></select></label>
        <label className="fld" style={{ flex: "1 1 160px" }}>{g.subject === "user" ? "الشخص" : "الدور"}
          <select className="inp" required value={g.subject_id} onChange={(e) => setG({ ...g, subject_id: e.target.value })}>
            <option value="">اختر…</option>{(g.subject === "user" ? people : roles).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
        <label className="fld">حتى (اختياري)<input className="inp" placeholder="يوم/شهر/سنة" value={g.expires_at} onChange={(e) => setG({ ...g, expires_at: e.target.value })} /></label>
        <button className="btn sm pri" disabled={!g.subject_id}>امنح</button>
      </form>
      <span className="mu">{s.note}</span>
      <h2 style={{ marginTop: 10 }}>الرد على من يبلّغ عبر تيليغرام</h2>
      <span className="mu">حين يُعتمد حكم بلاغ، يُجهَّز الرد من القالب الواحد (الحقيقة أولًا، دون أسماء أشخاص عاديين وأرقام). وحين يُصحَّح الحكم بعد الرد يُجهَّز تصحيح للبلاغ نفسه.</span>
      {Object.entries(d.tips.modes).map(([k, v]) => (
        <label key={k} className="chk"><input type="radio" name="tip-mode" checked={d.tips.mode === k} onChange={async () => {
          setD({ ...d, tips: { ...d.tips, mode: k } });
          try { await api("/api/tips/reply-mode", { method: "PUT", body: { mode: k } }); setM({ k: "ok", t: `صارت طريقة الرد: ${v}.` }); load(); } catch (x) { setM({ k: "err", t: (x as Error).message }); load(); }
        }} />{v}{k === "manual" ? " (الافتراضي: المحرّر يراجع النص ويضغط «أرسل»)" : " (يُرسل وحده إن لم يكن في النص اسم لم يُراجع؛ وإلا يتوقف وينتظر)"}</label>
      ))}
      {m && <div className={`msg ${m.k}`} role="status">{m.t}</div>}
    </section>
  );
}

type Rule = { rule: string; kept: number; replaced: number; total: number; kept_pct: number };

/** «دقة قواعد الخصوصية» (r3 I8): كم مرة أبقى المحررون ما أبرزته كل قاعدة في 90 يومًا. أرقام فقط، ولا يتغير شيء آليًا. */
export function PrivacyPrecision() {
  const [d, setD] = useState<{ days: number; rules: Rule[] } | null>(null);
  useEffect(() => { api<{ days: number; rules: Rule[] }>("/api/admin/privacy/precision").then(setD).catch(() => setD(null)); }, []);
  if (!d) return null;
  return (
    <section className="card" aria-labelledby="pp-h" data-privacy-precision>
      <h2 id="pp-h">دقة قواعد الخصوصية</h2>
      <span className="mu">لكل قاعدة أبرزت اسمًا في «فحص الخصوصية»: كم مرة أبقاه المحررون وكم مرة استبدلوه، في آخر {d.days} يومًا. قاعدة يُبقى ما تبرزه غالبًا قد تحتاج تعديلًا؛ لا يتغير شيء وحده.</span>
      {!d.rules.length ? <span className="mu">لا قرارات بعد.</span> : (
        <table className="tbl"><thead><tr><th>القاعدة</th><th>أُبقي</th><th>استُبدل</th><th>نسبة الإبقاء</th></tr></thead>
          <tbody>{d.rules.map((r) => <tr key={r.rule}><td>{r.rule}</td><td>{r.kept}</td><td>{r.replaced}</td><td>{r.kept_pct}%</td></tr>)}</tbody></table>
      )}
    </section>
  );
}
