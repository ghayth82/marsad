// «الحملات المنسّقة»: نص متقارب نشرته حسابات أو جهات مختلفة خلال وقت قصير. كل مجموعة مؤشر، والقرار للصحفي.
import { Estimate, estimateText } from "../../components/Estimate";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../../api";
import { Timeline } from "../../components/Charts";
import { ExportMenu } from "../../components/ExportMenu";
import { agoCount, fmtDateAr, fmtDateTimeAr } from "../../lib/i18n";
import { useCan } from "../../session";
import { LoadState, NotFound, useLoad, useSubmit } from "../../ui/LoadState";
import "../../styles/campaigns.css";

const ACCOUNTS = { one: "حساب", two: "حسابان", few: "حسابات", many: "حسابًا" };
import { hoursAr, kindsAr, pct, summary, type CampaignFull, type CampaignRow, type Settings } from "./campaignsLib";

type List = { campaigns: CampaignRow[]; settings: Settings; limits: Record<keyof Settings, [number, number]>; note: string;
  statuses: Record<string, string>; last_scan: string | null };
const PILL: Record<string, string> = { new: "p-warn", reviewed: "p-ok", dismissed: "p-n" };

export function Campaigns() {
  const { id } = useParams();
  const nav = useNavigate();
  const can = useCan();
  const [status, setStatus] = useState("");
  const [days, setDays] = useState(7);
  const [q, setQ] = useState("");
  const [msg, setMsg] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [scanning, guardScan] = useSubmit();
  const l = useLoad(() => api<List>(`/api/campaigns?${new URLSearchParams({ status, days: String(days), q })}`), [status, days, q], { keep: true });
  const d = l.data;
  const scan = () => guardScan(async () => {
    setMsg(null);
    try {
      const r = await api<{ posts: number; clusters: number; new: number; updated: number }>("/api/campaigns/scan", { method: "POST" });
      await l.reload();
      setMsg({ kind: "ok", text: r.new ? `وجدنا ${r.new === 1 ? "مجموعة جديدة" : r.new === 2 ? "مجموعتين جديدتين" : `${r.new} مجموعات جديدة`}.` : r.updated ? "لا مجموعات جديدة؛ حُدّثت مجموعات موجودة بمنشورات أحدث." : "لا مجموعات جديدة في آخر ما رُصد." });
    } catch (x) { setMsg({ kind: "err", text: (x as Error).message }); }
  });
  return (
    <div className={`cmp${id ? " has-detail" : ""}`}>
      <div className="cmp-list">
        <section className="card">
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <h2 style={{ flex: 1, minWidth: 200 }}>الحملات المنسّقة المحتملة</h2>
            {can("data.export") && <ExportMenu href="/api/campaigns/export" title="الحملات المنسّقة" formats={["xlsx", "docx", "print", "csv", "text"]} params={{ days, status }} />}
            <button type="button" className="btn sm pri" onClick={scan} disabled={scanning}>{scanning ? "نفحص…" : "افحص الحملات الآن"}</button>
          </div>
          <p className="mu" style={{ margin: "4px 0" }}>{d?.note ?? "مؤشر على نشر منسّق محتمل، لا حكم."}
            {d && <> نبحث عن نص متقارب من {agoCount(d.settings.min_accounts, ACCOUNTS)} فأكثر (حسابات أو جهات مختلفة) خلال {hoursAr(d.settings.window_hours)}. الفحص تلقائي كل عشر دقائق{d.last_scan ? `، وآخره ${fmtDateTimeAr(d.last_scan)}` : ""}.</>}</p>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <input className="inp" style={{ flex: "1 1 180px", height: 36 }} value={q} onChange={(e) => setQ(e.target.value)} placeholder="بحث في النص أو الحسابات" aria-label="بحث في الحملات" />
            <select className="inp" style={{ width: 150, height: 36 }} value={status} onChange={(e) => setStatus(e.target.value)} aria-label="الحالة">
              <option value="">كل الحالات</option>{d && Object.entries(d.statuses).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
            <select className="inp" style={{ width: 150, height: 36 }} value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="الفترة">
              <option value={1}>آخر يوم</option><option value={7}>آخر أسبوع</option><option value={30}>آخر شهر</option><option value={90}>آخر 3 أشهر</option>
            </select>
          </div>
          {msg && <div className={`msg ${msg.kind}`} role={msg.kind === "err" ? "alert" : "status"}>{msg.text}</div>}
          <LoadState l={l} what="الحملات" />
          {d && !d.campaigns.length && <p className="mu">{q || status ? "لا مجموعات تطابق البحث أو الحالة." : "لا مجموعات في هذه الفترة. تظهر هنا حين تنشر حسابات مختلفة النص نفسه تقريبًا في وقت قصير."}</p>}
          <ul style={{ listStyle: "none", padding: 0, margin: 0 }} aria-label="المجموعات">
            {d?.campaigns.map((c) => (
              <li key={c.id} className={`row${String(c.id) === id ? " on" : ""}`} style={{ cursor: "pointer", alignItems: "flex-start" }}>
                <button type="button" className="f" onClick={() => nav(`/campaigns/${c.id}`)} aria-current={String(c.id) === id ? "true" : undefined}
                  style={{ background: "none", border: "none", textAlign: "start", font: "inherit", color: "inherit", padding: 0, cursor: "pointer", minWidth: 0 }}>
                  <b style={{ display: "block", overflowWrap: "anywhere" }}>«{c.text.length > 160 ? c.text.slice(0, 160) + "…" : c.text}»</b>
                  <span className="mu">{summary(c)} · أول من نشر: <bdi>{c.first_account}</bdi> · {fmtDateTimeAr(c.first_at)}{c.kinds.length ? ` · ${kindsAr(c.kinds)}` : ""}</span>
                  {c.estimate && <span className="mu" style={{ display: "block" }}>{estimateText(c.estimate)}</span>}
                </button>
                <span className={`pill ${PILL[c.status] ?? "p-n"}`}>{c.status_ar}</span>
              </li>
            ))}
          </ul>
        </section>
        {can("system.manage") && d && <SettingsCard s={d.settings} limits={d.limits} onSaved={l.reload} />}
      </div>
      <div className="cmp-detail">
        {id ? <Detail id={id} onChanged={l.reload} /> : (
          <section className="card"><h2>اختر مجموعة</h2><p className="mu">اختر مجموعة من القائمة لترى نصها وحساباتها وتوقيت نشرها، ثم قرّر: افتح شائعة منها، أو علّمها «فُحصت»، أو «ليست حملة».</p></section>
        )}
      </div>
    </div>
  );
}

function Detail({ id, onChanged }: { id: string; onChanged: () => unknown }) {
  const can = useCan();
  const nav = useNavigate();
  const l = useLoad(() => api<CampaignFull>(`/api/campaigns/${id}`), [id], { notFound: true });
  const [note, setNote] = useState("");
  const [msg, setMsg] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [busy, guard] = useSubmit();
  const c = l.data;
  useEffect(() => { setNote(c?.note ?? ""); setMsg(null); }, [c?.id, c?.note]);
  if (l.notFound) return <NotFound what="المجموعة" back="/campaigns" backLabel="إلى الحملات المنسّقة" />;
  if (!c) return <LoadState l={l} what="المجموعة" />;
  const setStatus = (status: string) => guard(async () => {
    setMsg(null);
    try { await api(`/api/campaigns/${c.id}/status`, { method: "PUT", body: { status, note } }); await l.reload(); await onChanged(); setMsg({ kind: "ok", text: "حُفظ قرارك." }); }
    catch (x) { setMsg({ kind: "err", text: (x as Error).message }); }
  });
  const toClaim = () => guard(async () => {
    setMsg(null);
    try { const r = await api<{ id: number }>(`/api/campaigns/${c.id}/claim`, { method: "POST", body: {} }); await onChanged(); nav(`/claims/${r.id}`); }
    catch (x) { setMsg({ kind: "err", text: (x as Error).message }); }
  });
  const first = c.items[0];
  return (
    <section className="card" aria-label={`المجموعة ${c.id}`} data-campaign={c.id}>
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <h2 style={{ flex: 1 }}>مجموعة #{c.id}</h2>
        {(c.tier === "near" || (c.near_accounts?.length ?? 0) > 0) && <span className="pill p-warn" title="أعادت حسابات صياغة النص بكلمتين أو بالعامية">حسابات متقاربة{c.tier !== "near" && c.near_accounts?.length ? ` (${c.near_accounts.length})` : ""}</span>}
        {(c.tier === "slow" || c.tier === "image") && <span className="pill p-warn">{c.tier_ar}</span>}
        {!!c.hidden && <span className="pill p-bad" data-hidden-chars title={c.hidden_note}>حروف مخفية ({c.hidden})</span>}
        <span className={`pill ${PILL[c.status] ?? "p-n"}`}>{c.status_ar}</span>
      </div>
      <div className="msg warn">{c.note_ar}</div>
      {!!c.hidden && <div className="msg err">{c.hidden_note}: {c.hidden} من المنشورات. هذا بذاته مؤشر على تنسيق.</div>}
      <h3 style={{ fontSize: 15, margin: "10px 0 4px" }}>النص المشترك</h3>
      <p style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere", margin: 0 }} dir="auto">{c.text}</p>
      <span className="mu">{summary(c)} · أدنى تشابه بين المنشورات وأولها {pct(c.similarity)}</span>
      <Estimate e={c.estimate} open />
      <h3 style={{ fontSize: 15, margin: "12px 0 4px" }}>التوقيت</h3>
      <Timeline points={c.timeline} bucket="hour" />
      <h3 style={{ fontSize: 15, margin: "12px 0 4px" }}>أول من نشر</h3>
      {first && <p style={{ margin: 0 }}><b><bdi>{first.account}</bdi></b>{first.outlet && first.outlet !== first.account ? ` (${first.outlet})` : ""} · {fmtDateTimeAr(first.time)} · <a href={first.url} target="_blank" rel="noreferrer noopener">المنشور الأصلي</a></p>}
      <h3 style={{ fontSize: 15, margin: "12px 0 4px" }}>الحسابات والمنشورات</h3>
      <ol style={{ paddingInlineStart: 20, margin: 0 }}>
        {c.items.map((x) => (
          <li key={x.id} style={{ marginBottom: 4 }}>
            <b><bdi>{x.account}</bdi></b> · <span className="mu">{fmtDateTimeAr(x.time)} · {x.near ? "شبه نسخ: كلمات مشتركة" : "تشابه"} {pct(x.similarity)}</span><br />
            <a href={x.url} target="_blank" rel="noreferrer noopener" style={{ overflowWrap: "anywhere" }}>{x.title || "المنشور"}</a>
          </li>
        ))}
      </ol>
      <h3 style={{ fontSize: 15, margin: "12px 0 4px" }}>قرارك</h3>
      {c.claim_id ? <p>فُتحت منها شائعة: <Link to={`/claims/${c.claim_id}`}>افتح بطاقة الشائعة</Link></p> : null}
      {can("claims.create") ? (
        <>
          <label className="fld">ملاحظة (اختيارية)
            <textarea className="inp" rows={2} style={{ height: "auto", padding: 8 }} value={note} onChange={(e) => setNote(e.target.value)} placeholder="مثال: الحسابات أُنشئت في اليوم نفسه، أو: نص وكالة أنباء نقلته المواقع" /></label>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 6 }}>
            {!c.claim_id && <button type="button" className="btn pri" disabled={busy} onClick={toClaim}>افتح شائعة منها</button>}
            <button type="button" className="btn" disabled={busy} onClick={() => setStatus("reviewed")}>فُحصت</button>
            <button type="button" className="btn" disabled={busy} onClick={() => setStatus("dismissed")}>ليست حملة</button>
          </div>
        </>
      ) : <p className="mu">القرار على المجموعة لمن يملك صلاحية «إنشاء شائعة».</p>}
      {msg && <div className={`msg ${msg.kind}`} role={msg.kind === "err" ? "alert" : "status"}>{msg.text}</div>}
      <span className="mu" style={{ display: "block", marginTop: 8 }}>اكتُشفت {fmtDateAr(c.detected_at)}{c.params.window_hours ? ` بنافذة ${hoursAr(c.params.window_hours)}` : ""}.</span>
    </section>
  );
}

function SettingsCard({ s, limits, onSaved }: { s: Settings; limits: List["limits"]; onSaved: () => unknown }) {
  const [f, setF] = useState(s);
  const [msg, setMsg] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [busy, guard] = useSubmit();
  useEffect(() => setF(s), [s]);
  const num = (k: keyof Settings, label: string, step: number, hint: string) => (
    <label className="fld" style={{ flex: "1 1 160px" }}>{label}
      <input className="inp" type="number" min={limits[k][0]} max={limits[k][1]} step={step} value={f[k]} onChange={(e) => setF({ ...f, [k]: Number(e.target.value) })} />
      <span className="mu" style={{ fontSize: 12 }}>{hint}</span></label>
  );
  return (
    <details className="card">
      <summary><b>إعدادات الكشف</b> <span className="mu">(للمدير)</span></summary>
      <form onSubmit={(e) => { e.preventDefault(); guard(async () => {
        setMsg(null);
        try { await api("/api/campaigns/settings", { method: "PUT", body: f }); await onSaved(); setMsg({ kind: "ok", text: "حُفظت. تُطبَّق في الفحص التالي." }); }
        catch (x) { setMsg({ kind: "err", text: (x as Error).message }); }
      }); }}>
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
          {num("window_hours", "النافذة الزمنية (ساعات)", 1, "المنشورات المتقاربة خلال هذه المدة")}
          {num("min_accounts", "أقل عدد من الحسابات", 1, "حسابات أو جهات مختلفة")}
          {num("similarity", "درجة التشابه (0.3–0.95)", 0.05, "أعلى = نسخ أقرب إلى الحرفي")}
          {num("lookback_hours", "نفحص آخر (ساعات)", 6, "ما رُصد في هذه المدة")}
        </div>
        <button className="btn pri" disabled={busy} style={{ marginTop: 8 }}>{busy ? "يُحفظ…" : "احفظ"}</button>
        {msg && <div className={`msg ${msg.kind}`} role={msg.kind === "err" ? "alert" : "status"}>{msg.text}</div>}
      </form>
    </details>
  );
}
