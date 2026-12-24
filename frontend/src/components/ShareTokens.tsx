// «أرسل إلى المرصد» في «تفضيلاتي»: رموز شخصية للإضافة وللهاتف، صلاحيتها الوحيدة إنشاء ادّعاء باسمك.
import { askConfirm } from "../ui/confirm";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { countAr, fmtDateAr, W } from "../lib/i18n";
import { LoadState, useLoad, useSubmit } from "../ui/LoadState";

type Tok = { id: number; name: string; prefix: string; expires_at: string | null; revoked: boolean; expired: boolean; active: boolean;
  last_used_at: string | null; uses: number; created_at: string };
type Data = { tokens: Tok[]; scope: string; expiry_days: number[]; allowed: boolean; max_active: number };

const DAYS: Record<number, string> = { 7: "أسبوع", 30: "شهر", 90: "3 أشهر", 180: "6 أشهر", 365: "سنة" };

/** حالة الرمز بكلمات. */
export function tokenState(t: Pick<Tok, "revoked" | "expired">): string {
  return t.revoked ? "ملغى" : t.expired ? "انتهت صلاحيته" : "فعّال";
}

export function ShareTokens() {
  const l = useLoad(() => api<Data>("/api/me/share-tokens"), []);
  const [name, setName] = useState("");
  const [days, setDays] = useState(90);
  const [fresh, setFresh] = useState<{ id: number; token: string; name: string } | null>(null);
  const [err, setErr] = useState("");
  const [copied, setCopied] = useState(false);
  const [busy, guard] = useSubmit();
  const d = l.data;
  const create = (e: React.FormEvent) => {
    e.preventDefault();
    return guard(async () => {
      setErr(""); setCopied(false);
      try {
        const r = await api<Tok & { token: string }>("/api/me/share-tokens", { method: "POST", body: { name, expires_days: days } });
        setFresh({ id: r.id, token: r.token, name: r.name }); setName(""); await l.reload();
      } catch (x) { setErr((x as Error).message); }
    });
  };
  const revoke = (t: Tok) => guard(async () => {
    if (!(await askConfirm({ title: "إلغاء الرمز", message: `إلغاء الرمز «${t.name}»؟ لن تستطيع الإضافة أو الجهاز الذي يستعمله الإرسال بعده.`, ok: "ألغِ الرمز", danger: true }))) return;
    setErr("");
    try {
      await api(`/api/me/share-tokens/${t.id}`, { method: "DELETE" });
      if (fresh?.id === t.id) setFresh(null);  // الرمز الملغى لا يبقى معروضًا للنسخ
      await l.reload();
    } catch (x) { setErr((x as Error).message); }
  });
  return (
    <section className="card" aria-labelledby="share-h" id="send-to-marsad">
      <h2 id="share-h">أرسل إلى المرصد</h2>
      <p className="mu">رمز شخصي تلصقه في إضافة المتصفح، فترسل منها أي صفحة أو صورة أو نص محدد إلى المرصد لتصير شائعة تنتظر التحقق.
        صلاحيته الوحيدة: {d?.scope ?? "إنشاء شائعة باسمك"}. يظهر مرة واحدة، ويمكنك إلغاؤه في أي وقت. <Link to="/help?topic=send-to-marsad">طريقة التثبيت</Link></p>
      {!d ? <LoadState l={l} what="رموزك" /> : !d.allowed ? (
        <div className="msg warn">الإرسال إلى المرصد يحتاج صلاحية «إنشاء شائعة». اطلبها من المدير.</div>
      ) : (
        <>
          <form onSubmit={create} style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "end" }}>
            <label className="fld" style={{ flex: "1 1 220px" }}>اسم يذكّرك بمكانه
              <input className="inp" value={name} onChange={(e) => setName(e.target.value)} placeholder="مثل: متصفح المكتب" maxLength={120} /></label>
            <label className="fld">ينتهي بعد
              <select className="inp" value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="مدة الصلاحية">
                {d.expiry_days.map((n) => <option key={n} value={n}>{DAYS[n] ?? countAr(n, W.day)}</option>)}
              </select></label>
            <button className="btn pri" disabled={busy || !name.trim()}>{busy ? "لحظة…" : "أنشئ رمزًا"}</button>
          </form>
          {fresh && (
            <div className="msg ok" role="status" data-new-token>
              <b>رمز «{fresh.name}» جاهز. انسخه الآن؛ لن يظهر مرة أخرى.</b>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", marginTop: 6 }}>
                <code dir="ltr" style={{ overflowWrap: "anywhere", flex: "1 1 240px" }} data-token>{fresh.token}</code>
                <button type="button" className="btn sm" onClick={() => { navigator.clipboard?.writeText(fresh.token).then(() => setCopied(true)).catch(() => {}); }}>{copied ? "نُسخ" : "انسخ"}</button>
                <button type="button" className="btn sm" onClick={() => setFresh(null)}>تم</button>
              </div>
              <span className="mu">في الإضافة: «الإعدادات» ← الصق عنوان المرصد ({location.origin}) ثم هذا الرمز.</span>
            </div>
          )}
          {err && <div className="msg err" role="alert">{err}</div>}
          {d.tokens.length === 0 ? <p className="mu">لا رموز بعد.</p> : (
            <ul className="list" aria-label="رموزك" style={{ listStyle: "none", padding: 0, margin: "8px 0 0" }}>
              {d.tokens.map((t) => (
                <li key={t.id} className="row" style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", padding: "6px 0", borderTop: "1px solid var(--bd)" }}>
                  <span style={{ flex: "1 1 220px" }}><b>{t.name}</b> <span className={`pill ${t.active ? "p-ok" : "p-n"}`}>{tokenState(t)}</span><br />
                    <span className="mu">يبدأ بـ <bdi dir="ltr">{t.prefix}…</bdi> · أُنشئ {fmtDateAr(t.created_at)} · ينتهي {fmtDateAr(t.expires_at)} · {t.last_used_at ? `آخر استعمال ${fmtDateAr(t.last_used_at)}` : "لم يُستعمل بعد"}</span></span>
                  {t.active && <button type="button" className="btn sm" disabled={busy} onClick={() => revoke(t)}>ألغِه</button>}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  );
}
