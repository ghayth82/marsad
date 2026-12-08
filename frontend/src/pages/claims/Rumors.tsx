import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../../api";
import { useCan } from "../../session";
import { ExportMenu } from "../../components/ExportMenu";
import { RumorReturn } from "../../components/RumorReturn";
import { countAr, durationAr, fmtDateAr, W } from "../../lib/i18n";

const ACCOUNTS = { one: "حساب", two: "حسابان", few: "حسابات", many: "حسابًا" };
import "../../styles/intake.css";
import { LoadState, useLoad, useSubmit, wait } from "../../ui/LoadState";

type Sim = { clean: string; length: number; removed: string[]; whatsapp: { sender: string; time: string | null } | null; links: string[]; phones: string[];
  similar: { id: number; text: string; score: number; verdict: string | null; link: string }[] };
const APPEAR = { one: "ظهور", two: "ظهوران", few: "ظهورات", many: "ظهورًا" };
const TIMES = { one: "مرة", two: "مرتين", few: "مرات", many: "مرة", fem: true };

export type ClaimRow = { id: number; text: string; status: string; origin: string; first_seen_at: string | null; appearances: number; returns: number;
  verdict: { label: string; evidence_grade: string; status: string } | null };
type Radar = { term: string; count: number; expected: number; score: number; samples: string[] };
type Alert = { id: number; text: string; created_at: string; read: boolean };

export const STATUS: Record<string, [string, string]> = {
  new: ["p-warn", "جديد"], assigned: ["p-n", "مُسند"], investigating: ["p-ac", "قيد التحقق"], proposed: ["p-warn", "حكم مقترح"], verdict: ["p-ok", "حكم معتمد"], dismissed: ["p-n", "مرفوض"], archived: ["p-n", "مؤرشف"] };
export const labelPill = (l?: string) => (l === "صحيح" ? "p-ok" : l === "مضلل" || l === "مفبرك" ? "p-bad" : l ? "p-warn" : "p-n");

export function Rumors() {
  const can = useCan();
  const nav = useNavigate();
  const [radar, setRadar] = useState<Radar[]>([]);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const first = useRef(true);
  const l = useLoad(async () => {
    if (!first.current) await wait(250);  // بحث أثناء الكتابة: طلب واحد بعد أن يتوقف المستخدم
    first.current = false;
    return api<ClaimRow[]>(`/api/claims?${new URLSearchParams({ q, ...(status ? { status } : {}) })}`);
  }, [q, status], { keep: true });
  const claims = l.data ?? [];
  const [text, setText] = useState("");
  const [err, setErr] = useState("");
  const [sim, setSim] = useState<{ text: string; r: Sim } | null>(null);
  const [busy, guard] = useSubmit();
  useEffect(() => {
    api<Radar[]>("/api/rumors/radar").then(setRadar).catch(() => {});
    api<Alert[]>("/api/rumors/alerts").then(setAlerts).catch(() => {});
  }, []);
  // قبل التسجيل: كيف سيُحفظ النص (دون زوائد واتساب)، وهل في السجل ادّعاء مشابه
  useEffect(() => {
    if (text.trim().length < 10) { setSim(null); return; }
    const t = setTimeout(() => api<Sim>(`/api/claims/similar?${new URLSearchParams({ text: text.slice(0, 20000) })}`).then((r) => setSim({ text, r })).catch(() => {}), 400);
    return () => clearTimeout(t);
  }, [text]);
  const cur = sim && sim.text === text ? sim.r : null;
  const tooShort = text.trim().length < 10 || (cur !== null && cur.length < 10);
  const add = (e?: React.FormEvent) => {
    e?.preventDefault();
    return guard(async () => {
      setErr("");
      try { const c = await api<ClaimRow>("/api/claims", { method: "POST", body: { text } }); nav(`/claims/${c.id}`); }
      catch (x) { setErr((x as Error).message); }
    });
  };
  return (
    <div className="cols">
      <div className="grow">
        {alerts.filter((a) => !a.read).slice(0, 5).map((a) => {
          const m = a.text.match(/\/claims\/(\d+)/);
          return (
            <div key={a.id} className="msg err" role="alert" style={{ display: "flex", gap: 10, alignItems: "center" }}>
              <span style={{ flex: 1 }}>{a.text.replace(/التحقق السابق: \/claims\/\d+/, "")}</span>
              {m && <Link className="btn sm" to={`/claims/${m[1]}`}>التحقق السابق</Link>}
            </div>
          );
        })}
        <section className="card">
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <h2 style={{ flex: 1 }}>سجل الادّعاءات</h2>
            <ExportMenu dataset="claims" params={{ q }} status={status} />
            <input className="inp" style={{ width: 220, height: 36 }} value={q} onChange={(e) => setQ(e.target.value)} placeholder="بحث" aria-label="بحث في الادّعاءات" />
            <select className="inp" style={{ width: 150, height: 36 }} value={status} onChange={(e) => setStatus(e.target.value)} aria-label="الحالة">
              <option value="">كل الحالات</option>{Object.entries(STATUS).map(([k, [, l]]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </div>
          <LoadState l={l} what="الادّعاءات" />
          {l.data && !claims.length && (q || status) && <span className="mu">لا ادّعاءات تطابق البحث أو الحالة المختارة.</span>}
          {l.data && !claims.length && !q && !status && <span className="mu">لا ادّعاءات بعد. اكتب أول جملة تريد التحقق منها في بطاقة «ادّعاء جديد». وتُسجَّل ادّعاءات تلقائيًا من الأخبار المرصودة.</span>}
          {claims.map((c) => (
            <div key={c.id} className="row">
              <span className="f"><Link to={`/claims/${c.id}`}>{c.text}</Link><br />
                <span className="mu">{countAr(c.appearances, { ...APPEAR, zero: "لم يظهر في الأخبار بعد" })}{c.returns ? ` · عاد ${countAr(c.returns, TIMES)}` : ""}{c.origin === "auto" ? " · رُصد تلقائيًا" : ""}{c.first_seen_at ? ` · أول ظهور ${fmtDateAr(c.first_seen_at)}` : ""}</span></span>
              {c.verdict && <span className={`pill ${labelPill(c.verdict.label)}`}>{c.verdict.label}</span>}
              <span className={`pill ${STATUS[c.status]?.[0] ?? "p-n"}`}>{STATUS[c.status]?.[1] ?? c.status}</span>
            </div>
          ))}
        </section>
      </div>
      <div className="side">
        <Campaigns />
        {can("claims.create") && (
          <form className="card" onSubmit={add}>
            <h2>ادّعاء جديد</h2>
            <textarea className="inp" rows={4} style={{ height: "auto", padding: 10 }} value={text} onChange={(e) => setText(e.target.value)}
              placeholder="الجملة القابلة للتحقق كما وردت، أو الصق رسالة واتساب كما هي" aria-label="نص الادّعاء" />
            {cur && (cur.removed.length > 0 || cur.whatsapp) && cur.clean && <>
              <span className="mu">سيُحفظ هكذا (والأصل محفوظ معه){cur.whatsapp ? `، وأول ظهور وقت رسالة ${cur.whatsapp.sender}` : ""}:</span>
              <p className="smart-clean">{cur.clean.length > 5000 ? cur.clean.slice(0, 5000) + "…" : cur.clean}</p>
            </>}
            {cur && cur.similar.length > 0 && (
              <div className="msg warn similar-warn" role="alert">
                <b>ادّعاء مشابه موجود: «{cur.similar[0].text}»{cur.similar[0].verdict ? ` (الحكم: ${cur.similar[0].verdict})` : ""}</b>
                <div className="smart-actions">
                  <Link className="btn sm pri" to={cur.similar[0].link}>افتحه</Link>
                  <button type="button" className="btn sm" disabled={busy || tooShort} onClick={() => add()}>سجّله رغم ذلك</button>
                </div>
              </div>
            )}
            <RumorReturn text={text} />
            {err && <div className="msg err">{err}</div>}
            {!(cur && cur.similar.length > 0) && <button className="btn pri" disabled={tooShort || busy}>تسجيل وفتح البطاقة</button>}
            {tooShort && <span className="why-disabled" role="note">اكتب جملة كاملة: 10 أحرف على الأقل{cur && text.trim().length >= 10 ? " (بعد حذف الرموز وزوائد واتساب)" : ""}.</span>}
          </form>
        )}
        <section className="card">
          <h2>الرادار: مواضيع تتصاعد الآن</h2>
          <span className="mu">آخر 3 ساعات مقارنة بمعدل الأسبوع.</span>
          {!radar.length && <span className="mu">لا تصاعد غير معتاد.</span>}
          {radar.map((r) => (
            <div key={r.term} className="row"><span className="f"><Link to={`/live?q=${encodeURIComponent(r.term)}`}><b>{r.term}</b></Link><br /><span className="mu">{r.samples[0]}</span></span>
              <span className="pill p-warn">{r.count} مقابل {r.expected}</span></div>
          ))}
        </section>
        <a className="btn" href="/api/claims/export/claimreview">تصدير لمواقع التحقق (ClaimReview)</a>
      </div>
    </div>
  );
}

type Cluster = { kind: string; accounts: string[]; count: number; start: string; span_minutes: number; score: number; note: string;
  items: { id: number; author: string; url: string; title: string; time: string }[] };

/** مؤشرات الحملات المنسّقة على المنصات وتيليغرام. */
export function Campaigns() {
  const [d, setD] = useState<{ clusters: Cluster[]; items: number; note: string } | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  useEffect(() => { api<typeof d>("/api/social/campaigns?hours=24").then(setD).catch(() => {}); }, []);
  if (!d) return null;
  return (
    <section className="card" aria-label="الحملات المنسّقة">
      <h2>مؤشرات الحملات المنسّقة · 24 ساعة</h2>
      <span className="mu" style={{ fontSize: 12 }}>{d.note} <Link to="/campaigns">كل الحملات المنسّقة وتوقيتها</Link></span>
      {!d.clusters.length && <span className="mu">{d.items ? `لا مؤشرات في ${countAr(d.items, W.post)} من المنصات وتيليغرام.` : "لم يصل أي منشور من المنصات وتيليغرام في آخر 24 ساعة."}</span>}
      {d.clusters.map((c, i) => (
        <div key={i} className="row" style={{ flexDirection: "column", alignItems: "stretch" }}>
          <button className="btn sm" style={{ justifyContent: "space-between", display: "flex" }} onClick={() => setOpen(open === i ? null : i)}>
            <span>{c.kind}</span><span className="pill p-warn">{countAr(c.accounts.length, ACCOUNTS)} · {durationAr(c.span_minutes / 60)}</span>
          </button>
          {open === i && <>
            <span className="mu" style={{ fontSize: 12 }}>{c.note}</span>
            {c.items.map((x) => <a key={x.id} href={x.url} target="_blank" rel="noreferrer noopener" style={{ fontSize: 13 }}>@{x.author}: {x.title}</a>)}
          </>}
        </div>
      ))}
    </section>
  );
}
