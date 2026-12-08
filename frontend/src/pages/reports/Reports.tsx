// الشاشة 14 (جزء): الموجزات والتقارير، وملخص للمدير، وتصدير Word وPDF.
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../../api";
import { useCan } from "../../session";
import { countAr, tzAr, W } from "../../lib/i18n";
import { ExportMenu } from "../../components/ExportMenu";
import "../../styles/export.css";
import { LoadState, NotFound, useLoad, useSubmit } from "../../ui/LoadState";

type Row = { id: number; kind: string; local_date: string; created_at: string; auto: boolean; summary: string; title?: string };
type Counts = { new_claims: number; verdicts: number; returns: number };
type Content = { items: number; edited_or_deleted: number; top_outlets: { name: string; items: number }[];
  period: { start: string; end: string };
  rising_stories: { id: number; title: string; outlets: number; link: string }[];
  claims: { new_count: number; new: { id: number; text: string; link: string }[]; returns: { id: number; text: string; times: number; link: string }[];
    verdicts: { claim_id: number; label: string; grade: string; text: string; link: string; corrected?: boolean }[] };
  sources: { ok: number; error: number; new?: number; paused?: number; total: number; broken: { id: number; title: string; error: string }[] };
  sources_line?: string;
  compare?: { now: Counts; before: Counts };
  pending?: { claim_id: number; text: string; label: string; grade: string; since: string; link: string }[];
  alerts: { kind: string; text: string; at: string }[]; engine_cost_usd?: number | null };

const KIND: Record<string, string> = { morning: "الموجز الصباحي", weekly: "التقرير الأسبوعي", custom: "تقرير لفترة مختارة" };
const DAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"];
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const titleOf = (r: Row) => r.title ?? `${KIND[r.kind] ?? "تقرير"} · ${r.local_date}`;

export function Reports() {
  const { id } = useParams();
  if (id && !/^\d+$/.test(id)) return <NotFound what="التقرير" back="/reports" backLabel="كل التقارير" />;
  return id ? <ReportView id={Number(id)} /> : <ReportList />;
}

function ReportList() {
  const can = useCan();
  const nav = useNavigate();
  const l = useLoad(() => api<{ schedule: { morning: string; weekly: string; weekly_day: number; tz: string; tz_label?: string }; rows: Row[] }>("/api/reports"), []);
  const d = l.data;
  const [busy, guard] = useSubmit();
  const [err, setErr] = useState("");
  const week = new Date(); week.setDate(week.getDate() - 6);
  const [from, setFrom] = useState(iso(week));
  const [to, setTo] = useState(iso(new Date()));
  const gen = (k: string) => guard(async () => { setErr(""); try { await api(`/api/reports/${k}`, { method: "POST" }); await l.reload(); } catch (e) { setErr((e as Error).message); } });
  const custom = () => guard(async () => {
    setErr("");
    try { const r = await api<Row>("/api/reports/custom", { method: "POST", body: { start: from, end: to } }); nav(`/reports/${r.id}`); }
    catch (e) { setErr((e as Error).message); }
  });
  const reversed = !!from && !!to && to < from;
  if (!d) return <LoadState l={l} what="التقارير" />;
  return (
    <div className="cols">
      <section className="card grow">
        <h2>الموجزات والتقارير</h2>
        <span className="mu" style={{ fontSize: 13 }}>الموجز الصباحي يُنشأ تلقائيًا كل يوم الساعة {d.schedule.morning}، والتقرير الأسبوعي يوم {DAYS[d.schedule.weekly_day]} الساعة {d.schedule.weekly} (بتوقيت {d.schedule.tz_label || tzAr(d.schedule.tz)}). يصل ملخصهما على تيليغرام لمن ربط حسابه.</span>
        {!d.rows.length && <p className="mu">لا تقارير بعد.</p>}
        {d.rows.map((r) => (
          <div key={r.id} className="row">
            <span className="f"><Link to={`/reports/${r.id}`}><b>{titleOf(r)}</b></Link><br /><span className="mu" style={{ fontSize: 12, whiteSpace: "pre-wrap" }}>{r.summary.split("\n").slice(1, 2).join("")}</span></span>
            <span className="pill p-n">{r.auto ? "تلقائي" : "يدوي"}</span>
          </div>
        ))}
      </section>
      {can("monitor.view") && (
        <section className="card side">
          <h2>إنشاء الآن</h2>
          <button className="btn" disabled={busy} onClick={() => gen("morning")}>موجز آخر 24 ساعة</button>
          <button className="btn" disabled={busy} onClick={() => gen("weekly")}>تقرير آخر 7 أيام</button>
          <h3>تقرير لفترة تختارها</h3>
          <div style={{ display: "flex", gap: 6 }}>
            <label className="fld" style={{ flex: 1 }}>من<input className="inp" type="date" value={from} max={to} aria-invalid={reversed} aria-describedby={reversed ? "range-err" : undefined} onChange={(e) => setFrom(e.target.value)} /></label>
            <label className="fld" style={{ flex: 1 }}>إلى<input className="inp" type="date" value={to} min={from} aria-invalid={reversed} aria-describedby={reversed ? "range-err" : undefined} onChange={(e) => setTo(e.target.value)} /></label>
          </div>
          {reversed && <div id="range-err" className="msg warn" role="alert">تاريخ «إلى» قبل تاريخ «من». اجعل «من» أقدم التاريخين، ثم أنشئ التقرير.</div>}
          {(!from || !to) && <span className="mu" style={{ fontSize: 12 }}>اختر التاريخين ليُنشأ التقرير.</span>}
          <button className="btn pri" disabled={busy || !from || !to || reversed} onClick={custom}>أنشئ تقرير الفترة</button>
          {err && <div className="msg err">{err}</div>}
        </section>
      )}
    </div>
  );
}

/** «زيادة 1 عن الأسبوع السابق (كان 0)» بدل «أكثر بـ1 من الفترة السابقة (0)». */
export function trendText(now: number, before: number, prev = "الفترة السابقة"): string {
  const diff = now - before;
  if (diff === 0) return `كما في ${prev}`;
  return `${diff > 0 ? "زيادة" : "نقص"} ${Math.abs(diff).toLocaleString("en-US")} عن ${prev} (كان ${before.toLocaleString("en-US")})`;
}
export const prevOf = (kind: string) => (kind === "weekly" ? "الأسبوع السابق" : kind === "morning" ? "اليوم السابق" : "الفترة السابقة");

function Trend({ label, now, before, prev }: { label: string; now: number; before: number; prev: string }) {
  const diff = now - before;
  const cls = diff === 0 ? "mgr-same" : diff > 0 ? "mgr-up" : "mgr-down";
  const txt = trendText(now, before, prev);
  return <div><span className="mu">{label}</span><br /><b>{now}</b><br /><small className={cls}>{txt}</small></div>;
}

function ReportView({ id }: { id: number }) {
  const can = useCan();
  const l = useLoad(() => api<Row & { content: Content }>(`/api/reports/${id}`), [id], { notFound: true });
  const r = l.data;
  if (l.notFound) return <NotFound what="التقرير" back="/reports" backLabel="كل التقارير" />;
  if (!r) return <LoadState l={l} what="التقرير" />;
  const c = r.content;
  const list = (rows: { link: string; text: string }[], empty: string) => rows.length ? rows.map((x, i) => <div key={i} className="row"><Link className="f" to={x.link}>{x.text}</Link></div>) : <span className="mu">{empty}</span>;
  const src = c.sources;
  const waiting = src.new ?? Math.max(0, src.total - src.ok - src.error - (src.paused ?? 0));
  return (
    <div className="cols">
      <div className="grow">
        <section className="card">
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <h2 style={{ flex: 1 }}>{titleOf(r)}</h2>
            <ExportMenu href={`/api/export/report/${id}`} title={titleOf(r)} formats={["docx", "print", "xlsx", "text"]} />
            <Link className="btn sm" to="/reports">كل التقارير</Link>
          </div>
          <div className="g4">
            <div><b style={{ fontSize: 22 }}>{c.items}</b><br /><span className="mu">أخبار جديدة</span></div>
            <div><b style={{ fontSize: 22 }}>{c.claims.new_count}</b><br /><span className="mu">ادّعاءات جديدة</span></div>
            <div><b style={{ fontSize: 22 }}>{c.claims.verdicts.length}</b><br /><span className="mu">أحكام معتمدة</span></div>
            <div><b style={{ fontSize: 22 }}>{c.edited_or_deleted}</b><br /><span className="mu">عُدّلت أو حُذفت</span></div>
          </div>
        </section>
        {c.compare && (
          <section className="card" aria-label="ملخص للمدير">
            <h2>ملخص للمدير: هذه الفترة مقارنة بالسابقة</h2>
            <div className="mgr-grid">
              <Trend label="ادّعاءات جديدة" now={c.compare.now.new_claims} before={c.compare.before.new_claims} prev={prevOf(r.kind)} />
              <Trend label="أحكام معتمدة" now={c.compare.now.verdicts} before={c.compare.before.verdicts} prev={prevOf(r.kind)} />
              <Trend label="شائعات عادت" now={c.compare.now.returns} before={c.compare.before.returns} prev={prevOf(r.kind)} />
            </div>
          </section>
        )}
        {c.pending && (
          <section className="card" aria-label="يحتاج قرارك">
            <h2>يحتاج قرارك {c.pending.length > 0 && <span className="pill p-warn">{c.pending.length}</span>}</h2>
            {c.pending.length ? c.pending.map((p) => (
              <div key={p.claim_id} className="row">
                <Link className="f" to={p.link}>{p.text}</Link>
                <span className="pill p-n">مقترح: {p.label}</span>
              </div>
            )) : <span className="mu">لا أحكام تنتظر اعتمادك الآن.</span>}
          </section>
        )}
        <section className="card"><h2>القصص الصاعدة</h2>{list(c.rising_stories.map((s) => ({ link: s.link, text: `${s.title} — ${countAr(s.outlets, W.source)}` })), "لا قصص صاعدة.")}</section>
        <section className="card"><h2>شائعات عادت</h2>{list(c.claims.returns, "لم تعد شائعة مكشوفة.")}</section>
        <section className="card"><h2>أحكام معتمدة</h2>{list(c.claims.verdicts.map((v) => ({ link: v.link, text: `${v.label} (${v.grade})${v.corrected ? " — حكم مصحَّح" : ""}: ${v.text}` })), "لا أحكام جديدة.")}</section>
        <section className="card"><h2>ادّعاءات جديدة</h2>{list(c.claims.new, "لا ادّعاءات جديدة.")}</section>
      </div>
      <div className="side">
        <section className="card"><h2>أكثر الجهات نشرًا</h2>{c.top_outlets.length ? c.top_outlets.map((o) => <div key={o.name} className="row"><span className="f">{o.name}</span><b>{o.items}</b></div>) : <span className="mu">لا أخبار في الفترة.</span>}</section>
        <section className="card"><h2>المصادر</h2>
          <span>{c.sources_line ?? `المصادر المفعّلة ${countAr(src.total, W.source)}. تعمل: ${src.ok} · متوقفة: ${src.error} · بانتظار أول فحص: ${waiting}`}</span>
          {src.broken.map((s) => <div key={s.id} className="row"><span className="f mu" style={{ fontSize: 12 }}>{s.title}: {s.error}</span></div>)}</section>
        {c.alerts.length > 0 && <section className="card"><h2>تنبيهات عاجلة</h2>{c.alerts.map((a, i) => <div key={i} className="row"><span className="f" style={{ fontSize: 13 }}>{a.text}</span></div>)}</section>}
        {c.engine_cost_usd != null && can("engines.manage") && <section className="card"><h2>محركات الذكاء الاصطناعي</h2><span>أُنفق عليها في هذه الفترة <b>{c.engine_cost_usd.toFixed(2)}</b> دولار أمريكي.</span></section>}
      </div>
    </div>
  );
}
