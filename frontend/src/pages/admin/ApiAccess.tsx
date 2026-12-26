// البند 14: الواجهة البرمجية — رموز الوصول بصلاحيات وتاريخ انتهاء، إشعارات Webhook موقّعة، وتوثيق المسارات.
import { askConfirm } from "../../ui/confirm";
import { useEffect, useState } from "react";
import { api } from "../../api";
import { useSubmit } from "../../ui/LoadState";
import { fmtDateAr, fmtDateTimeAr } from "../../lib/i18n";
import { McpAccess } from "./McpAccess";

type Token = { id: number; name: string; prefix: string; scopes: string[]; expires_at: string | null; revoked: boolean; expired: boolean; last_used_at: string | null; uses: number;
  daily_limit?: number; used_today?: number; allow_ips?: string[] };
type Hook = { id: number; url: string; events: string[]; active: boolean; deliveries: { id: number; event: string; status: string; attempts: number; last_code: number; last_error: string; created_at: string }[] };
type Data = { tokens: Token[]; webhooks: Hook[]; scopes: Record<string, string>; events: Record<string, string> };
type Spec = { paths: Record<string, Record<string, { summary?: string }>> };

const fmt = (iso: string | null) => fmtDateAr(iso);

export function ApiAccess() {
  const [d, setD] = useState<Data | null>(null);
  const [spec, setSpec] = useState<Spec | null>(null);
  const [tk, setTk] = useState({ name: "", scopes: ["verdicts.read"] as string[], expires_days: 365, daily_limit: 200, allow_ips: "" });
  const [note, setNote] = useState("");
  const [hk, setHk] = useState({ url: "", events: ["verdict.approved", "verdict.corrected"] as string[] });
  const [shown, setShown] = useState<{ title: string; value: string } | null>(null);
  const [err, setErr] = useState("");
  const [busy, guard] = useSubmit();
  const load = () => api<Data>("/api/api-access").then(setD);
  useEffect(() => { load(); api<Spec>("/api/api-access/openapi.json").then(setSpec); }, []);
  if (!d) return null;
  const toggle = (list: string[], v: string) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  return (
    <div className="cols">
      <div className="grow">
        {shown && (
          <section className="card" style={{ borderColor: "var(--ac)" }}>
            <h2>{shown.title}</h2>
            <span className="mu">انسخه الآن واحفظه في النظام الآخر؛ لن يظهر مرة أخرى.</span>
            <code className="blk">{shown.value}</code>
            <div style={{ display: "flex", gap: 6 }}>
              <button className="btn sm" onClick={() => navigator.clipboard?.writeText(shown.value)}>نسخ</button>
              <button className="btn sm" onClick={() => setShown(null)}>نسختُه</button>
            </div>
          </section>
        )}
        {err && <div className="msg err">{err}</div>}
        {note && <div className="msg warn" role="status">{note}</div>}
        <section className="card">
          <h2>رموز الوصول</h2>
          <span className="mu">هذه الصفحة لقسم التقنية: تربط البرنامج ببرامج أخرى في مؤسستك. الصحفي لا يحتاجها.</span>
          {!d.tokens.length && <span className="mu">لا رموز بعد.</span>}
          {d.tokens.map((t) => (
            <div key={t.id} className="row">
              <span className="f"><b>{t.name}</b> <span className="mu" dir="ltr">{t.prefix}…</span><br />
                <span className="mu">{t.scopes.map((s) => d.scopes[s] ?? (s === "share.send" ? "أرسل إلى المرصد (رمز شخصي)" : s)).join("، ")} · ينتهي {fmt(t.expires_at)} · آخر استعمال {fmt(t.last_used_at)} ({t.uses}){t.scopes.includes("claims.write") ? ` · اليوم ${t.used_today ?? 0} من ${t.daily_limit ?? 200} شائعة` : ""}</span></span>
              {!t.revoked && t.scopes.includes("claims.write") && <TokenLimit t={t} onDone={load} onErr={setErr} />}
              {!t.revoked && <TokenIps t={t} onDone={load} onErr={setErr} />}
              <span className={`pill ${t.revoked || t.expired ? "p-n" : "p-ok"}`}>{t.revoked ? "مسحوب" : t.expired ? "منتهٍ" : "فعّال"}</span>
              {!t.revoked && <button className="btn sm danger" onClick={async () => { if (await askConfirm({ message: `سحب الرمز «${t.name}»؟ يتوقف النظام الذي يستعمله فورًا.`, ok: "اسحب الرمز", danger: true })) { await api(`/api/api-access/tokens/${t.id}`, { method: "DELETE" }); load(); } }}>سحب</button>}
            </div>
          ))}
        </section>
        <section className="card">
          <h2>إشعار برنامج آخر تلقائيًا (Webhook)</h2>
          <span className="mu">عند اعتماد حكم أو تصحيحه يُرسل البرنامج طلب POST موقّعًا: <code dir="ltr">X-Marsad-Signature: sha256=HMAC(السر، الطابع.الجسم)</code> والطابع في <code dir="ltr">X-Marsad-Timestamp</code>. يُعاد الإرسال عند الفشل حتى 6 مرات.</span>
          {!d.webhooks.filter((w) => w.active).length && <span className="mu">لا إشعارات بعد.</span>}
          {d.webhooks.filter((w) => w.active).map((w) => (
            <div key={w.id} className="card" style={{ padding: 10 }}>
              <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
                <code dir="ltr" style={{ flex: 1 }}>{w.url}</code>
                <button className="btn sm" onClick={async () => { await api(`/api/api-access/webhooks/${w.id}/test`, { method: "POST" }); load(); }}>اختبار</button>
                <button className="btn sm danger" onClick={async () => { if (await askConfirm({ message: "إيقاف هذا الإشعار؟ لن يصل البرنامج الآخر أي جديد.", ok: "أوقف الإشعار", danger: true })) { await api(`/api/api-access/webhooks/${w.id}`, { method: "DELETE" }); load(); } }}>إيقاف</button>
              </div>
              <span className="mu">{w.events.map((e) => d.events[e] ?? e).join("، ")}</span>
              {w.deliveries.slice(0, 5).map((x) => (
                <div key={x.id} className="row" style={{ fontSize: 12 }}>
                  <span className="f">{x.event} · {fmtDateTimeAr(x.created_at)}{x.last_error ? ` · ${x.last_error}` : ""}</span>
                  <span className={`pill ${x.status === "sent" ? "p-ok" : x.status === "failed" ? "p-bad" : "p-warn"}`}>{x.status === "sent" ? "أُرسل" : x.status === "failed" ? "فشل" : `محاولة ${x.attempts}`}{x.last_code ? ` (${x.last_code})` : ""}</span>
                </div>
              ))}
            </div>
          ))}
        </section>
        <McpAccess />
        <PartnerPreview />
        <TraceLeak />
        <section className="card">
          <h2>التوثيق</h2>
          <span className="mu">كل طلب يحمل <code dir="ltr">Authorization: Bearer &lt;الرمز&gt;</code>. الأحكام دون أسماء الصحفيين. <a href="/api/api-access/openapi.json" target="_blank" rel="noreferrer">مواصفة OpenAPI</a></span>
          {spec && Object.entries(spec.paths).flatMap(([path, ms]) => Object.entries(ms).map(([m, op]) => (
            <div key={m + path} className="row"><code dir="ltr" style={{ minWidth: 220 }}><b>{m.toUpperCase()}</b> {path}</code><span className="f">{op.summary}</span></div>
          )))}
        </section>
      </div>
      <div className="side">
        <section className="card">
          <h2>رمز جديد</h2>
          <form style={{ display: "flex", flexDirection: "column", gap: 8 }} onSubmit={(e) => { e.preventDefault(); guard(async () => {
            setErr("");
            setNote("");
            try { const r = await api<{ token?: string; name?: string; pending_approval?: boolean; message?: string }>("/api/api-access/tokens", { method: "POST", body: tk });
              if (r.pending_approval) { setNote(r.message ?? "ينتظر موافقة شخص ثانٍ."); return; }
              setShown({ title: `الرمز «${r.name}»`, value: r.token ?? "" }); setTk({ ...tk, name: "", allow_ips: "" }); load(); }
            catch (x) { setErr((x as Error).message); }
          }); }}>
            <label className="fld">الاسم<input className="inp" required value={tk.name} onChange={(e) => setTk({ ...tk, name: e.target.value })} placeholder="نظام النشر" /></label>
            {Object.entries(d.scopes).map(([k, ar]) => <label key={k} className="chk"><input type="checkbox" checked={tk.scopes.includes(k)} onChange={() => setTk({ ...tk, scopes: toggle(tk.scopes, k) })} />{ar}</label>)}
            <label className="fld">ينتهي بعد (يوم)<input className="inp" type="number" min={1} max={3650} value={tk.expires_days} onChange={(e) => setTk({ ...tk, expires_days: Number(e.target.value) })} /></label>
            {tk.scopes.includes("claims.write") && <label className="fld">حد يومي للشائعات المرسلة<input className="inp" type="number" min={1} max={5000} value={tk.daily_limit} onChange={(e) => setTk({ ...tk, daily_limit: Number(e.target.value) })} />
              <span className="mu" style={{ fontSize: 12 }}>ما يرسله الشريك يصل «بانتظار الفرز»، ولا يدخل قائمة الصحفيين قبل أن يقبله محرّر.</span></label>}
            <label className="fld">عناوين مسموحة (اختياري)<input className="inp" dir="ltr" value={tk.allow_ips} placeholder="203.0.113.7, 198.51.100.0/24" onChange={(e) => setTk({ ...tk, allow_ips: e.target.value })} />
              <span className="mu" style={{ fontSize: 12 }}>فارغ = من أي عنوان. إن حدّدت عناوين لا يُقبل الرمز من غيرها، فلا ينفع إن سُرق.</span></label>
            <span className="mu" style={{ fontSize: 12 }}>الشريك يرى ما أرسله هو والشائعات ذات الحكم المعتمد فقط، إلا إن اخترت «قراءة الشائعات قيد التحقق».</span>
            <button className="btn sm pri" disabled={busy}>إنشاء</button>
          </form>
        </section>
        <section className="card">
          <h2>Webhook جديد</h2>
          <form style={{ display: "flex", flexDirection: "column", gap: 8 }} onSubmit={(e) => { e.preventDefault(); guard(async () => {
            setErr("");
            try { const r = await api<{ secret: string }>("/api/api-access/webhooks", { method: "POST", body: hk }); setShown({ title: "سر التوقيع", value: r.secret }); setHk({ ...hk, url: "" }); load(); }
            catch (x) { setErr((x as Error).message); }
          }); }}>
            <label className="fld">الرابط<input className="inp" dir="ltr" required value={hk.url} onChange={(e) => setHk({ ...hk, url: e.target.value })} placeholder="https://cms.example.com/hooks/marsad" /></label>
            {Object.entries(d.events).map(([k, ar]) => <label key={k} className="chk"><input type="checkbox" checked={hk.events.includes(k)} onChange={() => setHk({ ...hk, events: toggle(hk.events, k) })} />{ar}</label>)}
            <button className="btn sm pri" disabled={busy}>إضافة</button>
          </form>
        </section>
      </div>
    </div>
  );
}


type PRow = { claim_id: number; internal: string; label: string; withheld: string; api: boolean; webhooks: boolean; federation: boolean;
  federation_why: string; payload: Record<string, unknown> | null };

/** «ما يخرج إلى الشركاء»: الأحكام الأخيرة كما تراها الواجهة البرمجية وWebhook وموجز الشركاء الآن، وسبب حجب ما لا يخرج. */
function PartnerPreview() {
  const [d, setD] = useState<{ rows: PRow[]; note: string } | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  useEffect(() => { api<{ rows: PRow[]; note: string }>("/api/api-access/preview").then(setD).catch(() => setD(null)); }, []);
  if (!d) return null;
  const yes = (b: boolean) => <span className={`pill ${b ? "p-ok" : "p-n"}`}>{b ? "يخرج" : "لا"}</span>;
  return (
    <section className="card" aria-labelledby="pp-h" data-partner-preview>
      <h2 id="pp-h">ما يخرج إلى الشركاء</h2>
      <span className="mu">{d.note}</span>
      {!d.rows.length && <span className="mu">لا أحكام معتمدة بعد.</span>}
      {d.rows.map((r) => (
        <div key={r.claim_id} className="row" style={{ flexWrap: "wrap", alignItems: "flex-start" }}>
          <span className="f"><a href={`/claims/${r.claim_id}`}>#{r.claim_id}</a> {r.label} · <span className="mu">{r.internal}</span>
            {r.withheld && <><br /><span className="msg warn" style={{ display: "inline-block", padding: "2px 8px" }}>محجوب: {r.withheld}</span></>}
            {!r.withheld && r.federation_why && <><br /><span className="mu">الموجز: {r.federation_why}</span></>}</span>
          <span className="mu">الواجهة {yes(r.api)} · Webhook {yes(r.webhooks)} · الموجز {yes(r.federation)}</span>
          {r.payload && <button className="btn sm" aria-expanded={open === r.claim_id} onClick={() => setOpen(open === r.claim_id ? null : r.claim_id)}>{open === r.claim_id ? "أخفِ" : "ما يراه الشريك"}</button>}
          {open === r.claim_id && r.payload && <pre dir="auto" style={{ width: "100%", whiteSpace: "pre-wrap", fontSize: 12 }}>{JSON.stringify(r.payload, null, 1)}</pre>}
        </div>
      ))}
    </section>
  );
}

function TokenLimit({ t, onDone, onErr }: { t: Token; onDone: () => void; onErr: (e: string) => void }) {
  const [v, setV] = useState(String(t.daily_limit ?? 200));
  return (
    <form style={{ display: "flex", gap: 4, alignItems: "center" }} onSubmit={async (e) => {
      e.preventDefault();
      try { await api(`/api/api-access/tokens/${t.id}/limit`, { method: "PUT", body: { daily_limit: Number(v) } }); onDone(); } catch (x) { onErr((x as Error).message); }
    }}>
      <input className="inp" type="number" min={1} max={5000} style={{ width: 90 }} aria-label={`الحد اليومي لرمز ${t.name}`} value={v} onChange={(e) => setV(e.target.value)} />
      <button className="btn sm">احفظ الحد</button>
    </form>
  );
}

/** عناوين مسموحة لرمز: فارغ = من أي عنوان. */
function TokenIps({ t, onDone, onErr }: { t: Token; onDone: () => void; onErr: (e: string) => void }) {
  const [v, setV] = useState((t.allow_ips ?? []).join(", "));
  return (
    <form style={{ display: "flex", gap: 4, alignItems: "center" }} onSubmit={async (e) => {
      e.preventDefault();
      try { await api(`/api/api-access/tokens/${t.id}/ips`, { method: "PUT", body: { allow_ips: v } }); onDone(); } catch (x) { onErr((x as Error).message); }
    }}>
      <input className="inp" dir="ltr" style={{ width: 170 }} aria-label={`العناوين المسموحة لرمز ${t.name}`} placeholder="أي عنوان" value={v} onChange={(e) => setV(e.target.value)} />
      <button className="btn sm">احفظ العناوين</button>
    </form>
  );
}

/** «من أي رمز خرج هذا؟»: كل عنصر يخرج إلى شريك يحمل علامة ref خاصة برمزه. */
function TraceLeak() {
  const [f, setF] = useState({ ref: "", claim_id: "" });
  const [r, setR] = useState<string>("");
  return (
    <section className="card" aria-labelledby="tl-h" data-trace>
      <h2 id="tl-h">من أي رمز خرج هذا؟</h2>
      <span className="mu">كل حكم أو شائعة تخرج إلى شريك تحمل علامة «ref» خاصة برمزه. إن رأيت موجزًا مسرَّبًا، الصق علامته ورقم الشائعة لتعرف الرمز.</span>
      <form className="row" style={{ gap: 6, flexWrap: "wrap" }} onSubmit={async (e) => {
        e.preventDefault();
        try { const x = await api<{ found: boolean; token: { name: string } | null }>("/api/api-access/trace", { method: "POST", body: { ref: f.ref.trim(), claim_id: Number(f.claim_id) } });
          setR(x.found && x.token ? `خرج من الرمز «${x.token.name}».` : "لا رمز يطابق هذه العلامة لهذه الشائعة."); } catch (x) { setR((x as Error).message); }
      }}>
        <label className="fld">العلامة (ref)<input className="inp" dir="ltr" required minLength={6} value={f.ref} onChange={(e) => setF({ ...f, ref: e.target.value })} /></label>
        <label className="fld">رقم الشائعة<input className="inp" type="number" required min={1} value={f.claim_id} onChange={(e) => setF({ ...f, claim_id: e.target.value })} /></label>
        <button className="btn sm">ابحث</button>
      </form>
      {r && <div className="msg" role="status">{r}</div>}
    </section>
  );
}
