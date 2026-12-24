// البند 13: «أدوات التحقق» — البلاغات، الأرقام الرسمية، الوعود، تفريغ التسجيلات، الأرشفة الفورية.
import { askConfirm } from "../../ui/confirm";
import { DateField } from "../../ui/DateField";
import { SnapshotEvidence, useStamps } from "../../components/SnapshotEvidence";
import { TipMatches } from "../../components/TipMatches";
import { TipReplies } from "../../components/TipReplies";
import { type Job, withJob } from "../../lib/jobs";
import { useEffect, useState } from "react";
import { Link, NavLink, Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { api, apiForm } from "../../api";
import { LoadState, useLoad, useSubmit } from "../../ui/LoadState";
import { useCan } from "../../session";
import { countAr, fmtDateAr, fmtDateTimeAr } from "../../lib/i18n";
import "../../styles/assistant.css";
import { AudioNav } from "../labs/AudioLab";
import { Sealed } from "../../ui/Sealed";

const fmt = (iso: string | null) => fmtDateTimeAr(iso);

export function Tools() {
  const can = useCan();
  const work = can("claims.create") || can("verdicts.propose") || can("verdicts.approve");
  const all = [
    { to: "workflow", ar: "سير العمل", what: "رتّب الشائعات حسب مرحلتها، وتابع من يعمل على ماذا ومتى موعده.", ok: work },
    { to: "tips", ar: "البلاغات", what: "استقبل ما يرسله الجمهور، وحوّل المهم منه إلى شائعة تتحقق منه.", ok: can("claims.create") },
    { to: "figures", ar: "الأرقام الرسمية", what: "احفظ الأرقام الرسمية، وقارن بها أي رقم يرد في خبر أو شائعة.", ok: can("monitor.view") || can("claims.create") },
    { to: "promises", ar: "الوعود", what: "تابع وعود المسؤولين، ويذكّرك البرنامج حين يحين موعدها.", ok: can("monitor.view") || can("claims.create") },
    // التفريغ صار تحت «الصوت»؛ المسار باقٍ (روابط التنبيهات) ولا يظهر تبويبًا هنا
    { to: "transcripts", ar: "تفريغ التسجيلات", what: "حوّل تسجيل مؤتمر إلى نص، وأبرز الجمل التي فيها أرقام ووقائع.", ok: can("labs.use"), hidden: true },
    { to: "archive", ar: "الأرشفة الفورية", what: "احفظ نسخة من صفحة قبل أن تُحذف أو تُعدَّل، مع لقطة لها.", ok: can("monitor.view") || can("claims.create") || can("cases.create") },
    { to: "corrections", ar: "سجل التصحيحات", what: "راجع كل حكم عُدّل بعد اعتماده: ما كان، وما صار، ولماذا.", ok: work },
  ];
  const tabs = all.filter((t) => t.ok && !("hidden" in t && t.hidden));
  /** أداة لا يملكها المستخدم: رسالة واضحة بدل صفحة فارغة وطلبات مرفوضة. */
  const guard = (to: string, el: React.ReactNode) => (all.find((t) => t.to === to)?.ok ? el : (
    <section className="card" role="alert"><h2>لا تملك صلاحية هذه الأداة</h2>
      <span className="mu">اطلبها من المدير، أو اختر من <Link to="/tools">الأدوات المتاحة لك</Link>.</span></section>));
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <nav className="tabs" aria-label="الأدوات">
        <NavLink to="/tools" end className={({ isActive }) => (isActive ? "on" : "")}>كل الأدوات</NavLink>
        {tabs.map((t) => <NavLink key={t.to} to={`/tools/${t.to}`} className={({ isActive }) => (isActive ? "on" : "")}>{t.ar}</NavLink>)}
      </nav>
      <Routes>
        <Route index element={tabs.length ? (
          <section className="card" aria-labelledby="tl-h">
            <h2 id="tl-h">أدوات التحقق</h2>
            <span className="mu">اختر ما تريد فعله:</span>
            <ul className="tl-list">
              {can("claims.create") && <li><Link to="/mission" data-mission-link><b>وضع المهمة</b><span>خطوات مرقّمة لمهمة واحدة: تحقق من رسالة واتساب أو صورة، أو أرشف صفحة، حتى الرد الجاهز.</span></Link></li>}
              {work && <li><Link to="/live-session"><b>جلسة مباشرة</b><span>تابع مؤتمرًا أو بثًا: الجمل التي تستحق التحقق تُبرز، وتسجّل أيًا منها شائعة بتوقيتها.</span></Link></li>}
              {tabs.map((t) => <li key={t.to}><Link to={`/tools/${t.to}`}><b>{t.ar}</b><span>{t.what}</span></Link></li>)}
              {/* أدوات المكتب (J5) */}
              {(work || can("labs.use")) && <li><Link to="/link-check" data-desk-link="link-check"><b>افحص الرابط</b><span>إلى أين يأخذ الرابط المختصر؟ منذ متى سُجّل موقعه؟ هل يقلّد موقعًا رسميًا؟ دون فتحه في متصفحك.</span></Link></li>}
              {work && <li><Link to="/crisis" data-desk-link="crisis"><b>حدث جارٍ</b><span>غرفة لحدث كبير (منخفض، زلزال، حرب): شائعاته وأخباره وبلاغاته، وما نعرفه وما لم يُتحقق منه، وتسليم المناوبة.</span></Link></li>}
              {work && <li><Link to="/election" data-desk-link="election"><b>مكتب الانتخابات</b><span>اربط ادّعاءات المرشحين والنواب بأصحابها، واضبط الموسم الانتخابي والصمت، وجهّز ادّعاءات الحملات هذا الأسبوع.</span></Link></li>}
              {(can("claims.create") || can("cases.create")) && <li><Link to="/field" data-desk-link="field"><b>التقط من الميدان</b><span>صوّر بهاتفك في مكان الحدث، بختم بصمة الملف وموقعك إن شئت، ويُرفع حين يعود الاتصال.</span></Link></li>}
              {can("verdicts.approve") && <li><Link to="/legal" data-desk-link="legal"><b>المخاطر القانونية وحق الرد</b><span>الإنذارات والشكاوى المفتوحة و«الحفظ القانوني»، والشائعات التي لم يُسجَّل فيها تواصل مع صاحب الادّعاء.</span></Link></li>}
            </ul>
          </section>) : <Navigate to="/" replace />} />
        <Route path="workflow" element={guard("workflow", <Board />)} />
        <Route path="corrections" element={guard("corrections", <Corrections />)} />
        <Route path="tips" element={guard("tips", <Tips />)} />
        <Route path="figures" element={guard("figures", <Figures />)} />
        <Route path="promises" element={guard("promises", <Promises />)} />
        <Route path="transcripts/:id?" element={guard("transcripts", <Transcripts />)} />
        <Route path="archive" element={guard("archive", <Archive />)} />
      </Routes>
    </div>
  );
}

function Msg({ m }: { m: { k: string; t: string } | null }) { return m ? <div className={`msg ${m.k}`}>{m.t}</div> : null; }

// ---------- البلاغات ----------

type Tip = { id: number; code: string; text: string; urls: string[]; media_id: number | null; media_kind: string; status: string;
  claim_id: number | null; replied_at: string | null; reply_text: string; note: string; can_reply: boolean; received_at: string; matches?: number };
const TIP_ST: Record<string, string> = { new: "جديد", claim: "صار شائعة", answered: "رُدّ عليه", rejected: "مرفوض" };

function Tips() {
  const nav = useNavigate();
  const [st, setSt] = useState("new");
  type D = { tips: Tip[]; counts: Record<string, number>; bot: { configured: boolean; username: string | null } };
  const l = useLoad(() => api<D>(`/api/tips?status=${st}`), [st], { keep: true });
  const d = l.data;
  const [m, setM] = useState<{ k: string; t: string } | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [form, setForm] = useState({ text: "", reply: true, note: "", reply_text: "" });
  const load = l.reload;
  if (!d) return <LoadState l={l} what="البلاغات" />;
  return (
    <div className="cols">
      <section className="card grow">
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <h2 style={{ flex: 1 }}>بلاغات الجمهور</h2>
          <div className="seg">{Object.entries(TIP_ST).map(([k, ar]) => <button key={k} className={st === k ? "on" : ""} onClick={() => setSt(k)}>{ar} ({d.counts[k] ?? 0})</button>)}</div>
          <button className="btn sm" onClick={async () => { const r = await api<{ tips: number }>("/api/tips/poll", { method: "POST" }); setM({ k: "ok", t: r.tips ? `وصل ${countAr(r.tips, { one: "بلاغ", two: "بلاغان", few: "بلاغات", many: "بلاغًا" })} جديد` : "لا بلاغات جديدة." }); load(); }} disabled={!d.bot.configured} title={d.bot.configured ? undefined : "يعمل بعد أن يربط المدير بوت تيليغرام للبلاغات (انظر البطاقة الجانبية)."}>افحص الآن</button>
          {!d.bot.configured && <span className="why-disabled" role="note">«افحص الآن» يعمل بعد ربط بوت تيليغرام للبلاغات.</span>}
        </div>
        <Msg m={m} />
        {!d.tips.length && <span className="mu">لا بلاغات هنا.</span>}
        {d.tips.map((t) => (
          <div key={t.id} className="row" style={{ alignItems: "flex-start" }}>
            <span className="f">
              <b>{t.code}</b> <span className="mu">· {fmt(t.received_at)}</span><br />
              <span style={{ whiteSpace: "pre-wrap" }}>{t.text || <span className="mu">بلا نص</span>}</span>
              {t.urls.map((u) => <div key={u}><a dir="ltr" href={u} target="_blank" rel="noreferrer noopener">{u}</a></div>)}
              {t.media_id && <div><Link to={`/${t.media_kind === "audio" ? "audio-lab" : "media-lab"}/${t.media_id}`}>افتح المرفق في المختبر ({t.media_kind === "image" ? "صورة" : t.media_kind === "video" ? "فيديو" : "صوت"})</Link></div>}
              {t.note && <div className="mu">{t.note}</div>}
              {t.status === "new" && <TipMatches tipId={t.id} count={t.matches ?? 0} canReply={t.can_reply} onSent={() => { setM({ k: "ok", t: `أُرسل الرد على ${t.code}.` }); load(); }} />}
              {t.claim_id && <div><Link to={`/claims/${t.claim_id}`}>بطاقة الشائعة</Link>{t.replied_at ? ` · رُدّ عليه ${fmt(t.replied_at)}` : ""}</div>}
              {open === t.id && (
                <div style={{ display: "flex", flexDirection: "column", gap: 8, marginTop: 8 }}>
                  <label className="fld">نص الشائعة<textarea className="inp" rows={2} value={form.text} onChange={(e) => setForm({ ...form, text: e.target.value })} /></label>
                  <label className="chk"><input type="checkbox" checked={form.reply} disabled={!t.can_reply} onChange={(e) => setForm({ ...form, reply: e.target.checked })} />جهّز ردًا لصاحب البلاغ حين يُعتمد الحكم (يظهر في «ردود جاهزة للإرسال»)</label>
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                    <button className="btn sm pri" onClick={async () => { try { const r = await api<{ claim_id: number }>(`/api/tips/${t.id}/claim`, { method: "POST", body: { text: form.text, reply: form.reply } }); nav(`/claims/${r.claim_id}`); } catch (e) { setM({ k: "err", t: (e as Error).message }); } }}>حوّله إلى شائعة</button>
                  </div>
                  <label className="fld">أو ارفضه — سبب داخلي<input className="inp" value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} /></label>
                  <label className="fld">رد لصاحب البلاغ (اختياري)<input className="inp" value={form.reply_text} disabled={!t.can_reply} onChange={(e) => setForm({ ...form, reply_text: e.target.value })} /></label>
                  <button className="btn sm danger" onClick={async () => { await api(`/api/tips/${t.id}/reject`, { method: "POST", body: { note: form.note, reply_text: form.reply_text } }); setOpen(null); load(); }}>رفض</button>
                </div>
              )}
            </span>
            <span className="pill p-n">{TIP_ST[t.status]}</span>
            {t.status === "new" && open !== t.id && <button className="btn sm" onClick={() => { setOpen(t.id); setForm({ text: t.text.replace(/https?:\/\/\S+/g, "").trim(), reply: t.can_reply, note: "", reply_text: "" }); }}>معالجة</button>}
          </div>
        ))}
      </section>
      <div className="side" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <TipReplies onChange={load} />
      <section className="card">
        <h2>كيف يعمل</h2>
        {d.bot.configured
          ? <span>يرسل الجمهور إلى البوت <b dir="ltr">@{d.bot.username}</b> نصًا أو رابطًا أو صورة أو تسجيلًا، فيصلهم رقم متابعة. شارك رابط البوت <a dir="ltr" href={`https://t.me/${d.bot.username}`} target="_blank" rel="noreferrer">t.me/{d.bot.username}</a>.</span>
          : <div className="msg warn">لم يُضف بوت تيليغرام بعد. يضيفه المدير من الإدارة ← التخزين والإعدادات.</div>}
        <span className="mu">لا نحفظ عن المُبلِّغ إلا ما يلزم لإرسال النتيجة إليه، ويُمحى بعد 90 يومًا. تصل البلاغات الجديدة كل دقيقة.</span>
      </section>
      </div>
    </div>
  );
}

// ---------- الأرقام الرسمية ----------

/** تاريخ الرقم الرسمي كما يكتبه الصحفي (30/9/2026، 9/2026، 2026، أو 2026-09-30) إلى صيغة الخادم. */
export function asOfIso(t: string): string {
  const s = (t || "").trim().replace(/[٠-٩]/g, (d) => String("٠١٢٣٤٥٦٧٨٩".indexOf(d)));
  let m = s.match(/^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$/);
  if (m) return `${m[3]}-${m[2].padStart(2, "0")}-${m[1].padStart(2, "0")}`;
  m = s.match(/^(\d{1,2})[/.-](\d{4})$/);
  if (m) return `${m[2]}-${m[1].padStart(2, "0")}`;
  return s;
}
/** للعرض: 2026-09-30 ← 30/9/2026، و2026-09 ← 9/2026. */
export function asOfAr(iso: string): string {
  const m = (iso || "").match(/^(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?$/);
  if (!m) return iso;
  return [m[3] && String(Number(m[3])), m[2] && String(Number(m[2])), m[1]].filter(Boolean).join("/");
}

type Fig = { id: number; indicator: string; value: number; unit: string; as_of: string; agency: string; url: string; keywords: string[]; note: string };

function Figures() {
  const [, guard] = useSubmit();
  const can = useCan();
  const [rows, setRows] = useState<Fig[]>([]);
  const [f, setF] = useState({ indicator: "", value: "", unit: "", as_of: "", agency: "", url: "", keywords: "" });
  const [m, setM] = useState<{ k: string; t: string } | null>(null);
  const [test, setTest] = useState("");
  const [hits, setHits] = useState<{ indicator: string; claimed: number; official: number; diff_pct: number | null; same: boolean; text?: string; diff_text?: string }[] | null>(null);
  const load = () => api<{ figures: Fig[] }>("/api/figures").then((r) => setRows(r.figures));
  useEffect(() => { load(); }, []);
  const manage = can("figures.manage");
  return (
    <div className="cols">
      <section className="card grow">
        <h2>جدول الأرقام الرسمية</h2>
        <span className="mu">كل رقم يرد في شائعة أو خبر يُقارن بآخر قيمة للمؤشر نفسه هنا. المقارنة دليل تقرّه أنت، لا حكم.</span>
        <div className="tw"><table>
          <thead><tr><th>المؤشر</th><th>القيمة</th><th>التاريخ</th><th>الجهة</th><th>الكلمات</th>{manage && <th />}</tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.id}><td>{r.url ? <a href={r.url} target="_blank" rel="noreferrer noopener">{r.indicator}</a> : r.indicator}</td>
              <td>{r.value} {r.unit}</td><td dir="ltr">{asOfAr(r.as_of)}</td><td>{r.agency}</td><td className="mu">{r.keywords.join("، ")}</td>
              {manage && <td><button className="btn sm" onClick={async () => { if (await askConfirm({ message: `حذف «${r.indicator}» بتاريخ ${r.as_of}؟`, ok: "احذف الرقم", danger: true })) { await api(`/api/figures/${r.id}`, { method: "DELETE" }); load(); } }}>حذف</button></td>}</tr>))}</tbody>
        </table></div>
        {!rows.length && <span className="mu">الجدول فارغ.</span>}
      </section>
      <div className="side">
        {manage && (
          <section className="card">
            <h2>إضافة رقم</h2>
            <form style={{ display: "flex", flexDirection: "column", gap: 8 }} onSubmit={(e) => { e.preventDefault(); guard(async () => {
              setM(null);
              try { await api("/api/figures", { method: "POST", body: { ...f, as_of: asOfIso(f.as_of) } }); setF({ indicator: "", value: "", unit: "", as_of: "", agency: "", url: "", keywords: "" }); load(); setM({ k: "ok", t: "أُضيف." }); }
              catch (x) { setM({ k: "err", t: (x as Error).message }); }
            }); }}>
              <label className="fld">المؤشر<input className="inp" required value={f.indicator} onChange={(e) => setF({ ...f, indicator: e.target.value })} placeholder="معدل البطالة" /></label>
              <div style={{ display: "flex", gap: 6 }}>
                <label className="fld" style={{ flex: 1 }}>القيمة<input className="inp" required value={f.value} onChange={(e) => setF({ ...f, value: e.target.value })} /></label>
                <label className="fld" style={{ flex: 1 }}>الوحدة<input className="inp" value={f.unit} onChange={(e) => setF({ ...f, unit: e.target.value })} placeholder="٪" /></label>
              </div>
              <label className="fld">التاريخ (يوم/شهر/سنة، أو شهر/سنة، أو السنة)<input className="inp" dir="ltr" required value={f.as_of} onChange={(e) => setF({ ...f, as_of: e.target.value })} placeholder="30/9/2026 أو 9/2026 أو 2026" /></label>
              <label className="fld">الجهة<input className="inp" value={f.agency} onChange={(e) => setF({ ...f, agency: e.target.value })} /></label>
              <label className="fld">الرابط<input className="inp" dir="ltr" value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} /></label>
              <label className="fld">كلمات تدل عليه في الأخبار (بفواصل)<input className="inp" value={f.keywords} onChange={(e) => setF({ ...f, keywords: e.target.value })} placeholder="البطالة، العاطلين عن العمل" /></label>
              <button className="btn sm pri">إضافة</button>
            </form>
            <Msg m={m} />
            <label className="fld">أو أضف جدولًا كاملًا (ملف CSV من Excel بأعمدة: المؤشر، القيمة، الوحدة، التاريخ، الجهة، الرابط، الكلمات)
              <input type="file" accept=".csv,.tsv,.txt,.xlsx,text/csv" onChange={async (e) => {
                const file = e.target.files?.[0]; if (!file) return;
                const fd = new FormData(); fd.append("file", file);
                try { const r = await withJob(await apiForm<{ added: number; errors: string[] } | Job<{ added: number; errors: string[] }>>("/api/figures/import?background=1", fd), (t) => setM({ k: "", t })); setM({ k: r.errors.length ? "warn" : "ok", t: (r.added ? `أُضيف ${countAr(r.added, { one: "رقم", two: "رقمان", few: "أرقام", many: "رقمًا", zero: "لم يُضف أي رقم" })}. ${r.errors.join(" · ")}` : "لم يُضف أي رقم") }); load(); }
                catch (x) { setM({ k: "err", t: (x as Error).message }); }
                e.target.value = "";
              }} /></label>
          </section>
        )}
        <section className="card">
          <h2>جرّب نصًا</h2>
          <textarea className="inp" rows={3} value={test} onChange={(e) => setTest(e.target.value)} placeholder="ارتفعت نسبة البطالة إلى 30٪" aria-label="نص للتجربة" />
          <button className="btn sm" onClick={async () => setHits((await api<{ matches: NonNullable<typeof hits> }>("/api/figures/match", { method: "POST", body: { text: test } })).matches)}>قارن</button>
          {hits && (hits.length ? hits.map((h, i) => <div key={i} className="row"><span className="f">{h.indicator}: {h.text ?? `${h.claimed} مقابل ${h.official}`}</span><span className={`pill ${h.same ? "p-ok" : "p-warn"}`}>{h.diff_text ?? (h.same ? "مطابق" : `فرق ${h.diff_pct}٪`)}</span></div>) : <span className="mu">لم نجد في النص رقمًا قرب اسم مؤشر في الجدول.</span>)}
        </section>
      </div>
    </div>
  );
}

// ---------- الوعود ----------

type Prom = { id: number; entity_id: number; entity: string; text: string; said_at: string | null; source_url: string; due_at: string | null;
  status: string; status_ar: string; evidence_url: string; evidence_note: string; overdue: boolean; history: { at: string; status: string; note: string; url?: string }[] };

function Promises() {
  const [, guard] = useSubmit();
  const can = useCan();
  const [st, setSt] = useState("");
  const l = useLoad(() => api<{ promises: Prom[]; statuses: Record<string, string> }>(`/api/promises${st ? `?status=${st}` : ""}`), [st], { keep: true });
  const d = l.data;
  const [f, setF] = useState({ entity_name: "", text: "", said_at: "", due_at: "", source_url: "" });
  const [m, setM] = useState<{ k: string; t: string } | null>(null);
  const [upd, setUpd] = useState<{ id: number; status: string; evidence_url: string; evidence_note: string } | null>(null);
  const load = l.reload;
  if (!d) return <LoadState l={l} what="الوعود" />;
  return (
    <div className="cols">
      <section className="card grow">
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <h2 style={{ flex: 1 }}>الوعود والتصريحات</h2>
          <select className="inp" style={{ width: 170 }} value={st} onChange={(e) => setSt(e.target.value)} aria-label="الحالة">
            <option value="">كل الحالات</option>{Object.entries(d.statuses).map(([k, ar]) => <option key={k} value={k}>{ar}</option>)}
          </select>
        </div>
        <Msg m={m} />
        {!d.promises.length && <span className="mu">لا وعود تُتابع. أضف وعدًا، أو اضغط «تتبّع كوعد» على تصريح في صفحة الشخص أو الجهة.</span>}
        {d.promises.map((p) => (
          <div key={p.id} className="row" style={{ alignItems: "flex-start" }}>
            <span className="f">
              <Link to={`/entities/${p.entity_id}`}><b>{p.entity}</b></Link>: «{p.text}»<br />
              <span className="mu">قاله {p.said_at ? fmtDateAr(p.said_at) : "—"}{p.source_url && <> · <a href={p.source_url} target="_blank" rel="noreferrer noopener">المصدر</a></>} · الموعد {p.due_at ? fmtDateAr(p.due_at) : "غير محدد"}</span>
              {p.evidence_note && <div className="mu">الدليل: {p.evidence_note} {p.evidence_url && <a href={p.evidence_url} target="_blank" rel="noreferrer noopener">رابط</a>}</div>}
              {upd?.id === p.id && (
                <div style={{ display: "flex", flexDirection: "column", gap: 6, marginTop: 6 }}>
                  <select className="inp" value={upd.status} onChange={(e) => setUpd({ ...upd, status: e.target.value })} aria-label="الحالة الجديدة">
                    {Object.entries(d.statuses).map(([k, ar]) => <option key={k} value={k}>{ar}</option>)}</select>
                  <input className="inp" dir="ltr" placeholder="رابط الدليل" value={upd.evidence_url} onChange={(e) => setUpd({ ...upd, evidence_url: e.target.value })} />
                  <input className="inp" placeholder="ملاحظة الدليل" value={upd.evidence_note} onChange={(e) => setUpd({ ...upd, evidence_note: e.target.value })} />
                  <button className="btn sm pri" onClick={async () => { try { await api(`/api/promises/${p.id}`, { method: "PATCH", body: upd }); setUpd(null); load(); } catch (x) { setM({ k: "err", t: (x as Error).message }); } }}>حفظ</button>
                </div>
              )}
            </span>
            <span className={`pill ${p.overdue ? "p-bad" : p.status === "kept" ? "p-ok" : p.status === "broken" ? "p-bad" : p.status === "partial" ? "p-warn" : "p-n"}`}>{p.overdue ? "حان موعده" : p.status_ar}</span>
            {can("claims.create") && upd?.id !== p.id && <button className="btn sm" onClick={() => setUpd({ id: p.id, status: p.status, evidence_url: p.evidence_url, evidence_note: "" })}>تحديث</button>}
          </div>
        ))}
      </section>
      {can("claims.create") && (
        <section className="card side">
          <h2>تتبّع وعد</h2>
          <form style={{ display: "flex", flexDirection: "column", gap: 8 }} onSubmit={(e) => { e.preventDefault(); guard(async () => {
            setM(null);
            try { await api("/api/promises", { method: "POST", body: { ...f, said_at: f.said_at || null, due_at: f.due_at || null } }); setF({ entity_name: "", text: "", said_at: "", due_at: "", source_url: "" }); load(); setM({ k: "ok", t: "بدأت المتابعة. سيصلك تذكير حين يحين الموعد." }); }
            catch (x) { setM({ k: "err", t: (x as Error).message }); }
          }); }}>
            <label className="fld">صاحب الوعد<input className="inp" required value={f.entity_name} onChange={(e) => setF({ ...f, entity_name: e.target.value })} placeholder="وزير الأشغال" /></label>
            <label className="fld">نص الوعد<textarea className="inp" required rows={2} value={f.text} onChange={(e) => setF({ ...f, text: e.target.value })} /></label>
            <DateField label="تاريخ التصريح" value={f.said_at} onChange={(v) => setF({ ...f, said_at: v })} />
            <DateField label="موعد الوفاء" value={f.due_at} onChange={(v) => setF({ ...f, due_at: v })} />
            <label className="fld">رابط المصدر<input className="inp" dir="ltr" value={f.source_url} onChange={(e) => setF({ ...f, source_url: e.target.value })} /></label>
            <button className="btn sm pri">ابدأ المتابعة</button>
          </form>
        </section>
      )}
    </div>
  );
}

// ---------- تفريغ التسجيلات ----------

type Seg = { i: number; start: number; end: number; speaker: string; text: string; reasons: string[] };
const ts = (s: number) => { const x = Math.floor(s || 0); return `${String(Math.floor(x / 60)).padStart(2, "0")}:${String(x % 60).padStart(2, "0")}`; };

function Transcripts() {
  const can = useCan();
  const nav = useNavigate();
  const [list, setList] = useState<{ media_id: number; kind: string; filename: string; available: boolean; summary: string; checkable: number }[]>([]);
  const [cur, setCur] = useState<{ media_id: number; filename: string; available: boolean; summary: string; segments: Seg[]; checkable: number } | null>(null);
  const [only, setOnly] = useState(true);
  const [busy, setBusy] = useState(false);
  const [m, setM] = useState<{ k: string; t: string } | null>(null);
  const loadList = () => api<{ media: typeof list }>("/api/transcripts").then((r) => setList(r.media));
  useEffect(() => { loadList(); }, []);
  const open = async (id: number) => { setM(null); setCur(await api(`/api/transcripts/${id}`)); };
  const run = async (id: number) => {
    setBusy(true); setM(null);
    try {
      const r = await api<NonNullable<typeof cur>>(`/api/transcripts/${id}`, { method: "POST" });
      setCur(r); loadList();
      // لا محرك تفريغ: يقال ذلك صراحة بدل ألا يتغير شيء (فحص 24 ديسمبر)
      setM(r.available ? { k: "ok", t: "فُرّغ التسجيل." } : { k: "warn", t: `لم يُفرَّغ: ${r.summary || "محرك التفريغ غير موصول في هذا التثبيت"}. يوصله المدير من «الإعدادات»، ويبقى التسجيل محفوظًا.` });
    } catch (x) { setM({ k: "err", t: (x as Error).message }); } finally { setBusy(false); }
  };
  const segs = cur ? cur.segments.filter((s) => !only || s.reasons.length) : [];
  return (
    <>
    <AudioNav />
    <div className="cols">
      <section className="card grow">
        {!cur ? <span className="mu">اختر تسجيلًا من القائمة، أو ارفع تسجيل مؤتمر من <Link to="/audio-lab">مختبر الصوت</Link> أو فيديو من <Link to="/media-lab">مختبر الصور والفيديو</Link>.</span> : (<>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <h2 style={{ flex: 1 }}>{cur.filename || `تسجيل #${cur.media_id}`}</h2>
            <label className="chk"><input type="checkbox" checked={only} onChange={(e) => setOnly(e.target.checked)} />الجمل القابلة للتحقق فقط ({cur.checkable})</label>
            {!cur.available && <button className="btn sm pri" disabled={busy} onClick={() => run(cur.media_id)}>{busy ? "يفرّغ…" : "فرّغ الآن"}</button>}
          </div>
          <span className="mu">{cur.summary}. نُبرز الجمل التي فيها أرقام أو نسب أو مقارنات أو «الأول والأكبر» أو تواريخ أو وقائع منسوبة لأحد.</span>
          <Msg m={m} />
          {segs.map((s) => (
            <div key={s.i} className="row" style={{ alignItems: "flex-start", background: s.reasons.length ? "var(--acs)" : undefined, borderRadius: 8, padding: 8 }}>
              <span className="mu" dir="ltr" style={{ minWidth: 44 }}>{ts(s.start)}</span>
              <span className="f">{s.speaker && <b>{s.speaker}: </b>}{s.text}
                {s.reasons.length > 0 && <div style={{ display: "flex", gap: 4, flexWrap: "wrap", marginTop: 4 }}>{s.reasons.map((r) => <span key={r} className="pill p-ac">{r}</span>)}</div>}</span>
              {can("claims.create") && <button className="btn sm" onClick={async () => { const r = await api<{ claim_id: number }>(`/api/transcripts/${cur.media_id}/claim`, { method: "POST", body: { i: s.i } }); nav(`/claims/${r.claim_id}`); }}>حوّلها إلى شائعة</button>}
            </div>
          ))}
        </>)}
      </section>
      <section className="card side">
        <h2>التسجيلات</h2>
        {!list.length && <span className="mu">لا تسجيلات صوت أو فيديو بعد.</span>}
        {list.map((x) => (
          <button key={x.media_id} type="button" className="row" onClick={() => open(x.media_id)}
            style={{ border: "none", borderBottom: "1px solid var(--bd)", background: cur?.media_id === x.media_id ? "var(--acs)" : "none", textAlign: "start", fontFamily: "inherit", color: "var(--tx)", cursor: "pointer" }}>
            <span className="f">{x.filename || `#${x.media_id}`}<br /><span className="mu">{x.kind === "video" ? "فيديو" : "صوت"} · {x.available ? countAr(x.checkable, { one: "جملة", two: "جملتان", few: "جمل", many: "جملة", fem: true, zero: "لا جمل" }) + " قابلة للتحقق" : "لم يُفرَّغ"}</span></span>
          </button>
        ))}
        <span className="mu">{cur && !cur.available ? "التفريغ غير مفعّل في هذا التثبيت بعد." : "التفريغ يعمل على هذا الجهاز حين يوصل المدير محركه."} البث المباشر غير مشمول.</span>
      </section>
    </div>
    </>
  );
}

// ---------- الأرشفة الفورية ----------

type Snap = { id: number; url: string; title: string; sha256: string; status: string; error: string; has_screenshot: boolean; wayback_status: string; wayback_url: string; created_at: string; claim_id: number | null };

function Archive() {
  const can = useCan();
  const write = can("claims.create") || can("cases.create");  // الأرشفة كتابة: «يقرأ فقط» يرى الأرشيف ولا يضيف
  const [rows, setRows] = useState<Snap[]>([]);
  const [url, setUrl] = useState("");
  const [wb, setWb] = useState(false);
  const [busy, setBusy] = useState(false);
  const [m, setM] = useState<{ k: string; t: string } | null>(null);
  const load = () => api<{ snapshots: Snap[] }>("/api/snapshots").then((r) => setRows(r.snapshots));
  useEffect(() => { load(); }, []);
  const [stamps, addStamp] = useStamps(rows.filter((s) => s.status === "ok").map((s) => s.id));
  return (
    <div className="cols">
      <section className="card grow">
        <h2>الأرشفة الفورية</h2>
        {!rows.length && <span className="mu">لم يُؤرشف رابط بعد.</span>}
        {rows.map((s) => (
          <div key={s.id} className="row">
            <span className="f"><a href={s.url} target="_blank" rel="noreferrer noopener">{s.title || s.url}</a><br />
              <Sealed hash={s.sha256} />
              <span className="mu"> · {fmt(s.created_at)}{s.claim_id ? <> · <Link to={`/claims/${s.claim_id}`}>الشائعة</Link></> : null}</span>
              {s.status !== "ok" && <div className="msg err" style={{ marginTop: 4 }}>{s.error}</div>}</span>
            {s.status === "ok" && <a className="btn sm" href={`/api/snapshots/${s.id}/html`}>النسخة</a>}
            {s.has_screenshot && <a className="btn sm" href={`/api/snapshots/${s.id}/screenshot`} target="_blank" rel="noreferrer">اللقطة</a>}
            {s.wayback_url && <a className="btn sm" href={s.wayback_url} target="_blank" rel="noreferrer noopener">في أرشيف الإنترنت</a>}
            {s.status === "ok" && <SnapshotEvidence id={s.id} stamp={stamps[s.id]} onStamp={addStamp} write={write} />}
          </div>
        ))}
      </section>
      {write && <section className="card side">
        <h2>أرشف رابطًا</h2>
        <form style={{ display: "flex", flexDirection: "column", gap: 8 }} onSubmit={async (e) => {
          e.preventDefault(); setBusy(true); setM(null);
          // الخطأ يظهر مرة واحدة: تحت الرابط في القائمة؛ هنا إشارة إليه فقط
          try { const s = await api<Snap>("/api/snapshots", { method: "POST", body: { url, wayback: wb } }); setM(s.status === "ok" ? { k: "ok", t: "أُرشف." } : { k: "err", t: "لم تكتمل الأرشفة. السبب مكتوب تحت الرابط في «الأرشيف الفوري»." }); setUrl(""); load(); }
          catch (x) { setM({ k: "err", t: (x as Error).message }); } finally { setBusy(false); }
        }}>
          <input className="inp" dir="ltr" placeholder="https://" required value={url} onChange={(e) => setUrl(e.target.value)} aria-label="الرابط" />
          <label className="chk"><input type="checkbox" checked={wb} onChange={(e) => setWb(e.target.checked)} />احفظه في «أرشيف الإنترنت» العام أيضًا (يُرسل الرابط إلى جهة خارجية)</label>
          <button className="btn sm pri" disabled={busy}>{busy ? "يؤرشف…" : "أرشف الآن"}</button>
        </form>
        <Msg m={m} />
        <span className="mu">تُحفظ الصفحة كما وصلت ونصها، وبصمة الملف (تثبت أنه لم يتغير)، ولقطة كاملة إن توفّر متصفح على الجهاز. الروابط في مسودات القصص تُحفظ وحدها داخل تحقيقها.</span>
      </section>}
    </div>
  );
}

// ---------- سير العمل (البند 14) ----------

type WClaim = { id: number; text: string; state_ar: string; priority: string; priority_ar: string; assignee: string; due_at: string | null; overdue: boolean };

function Board() {
  const can = useCan();
  const [d, setD] = useState<{ columns: { key: string; title: string; claims: WClaim[] }[]; sla: Record<string, number>; priorities: Record<string, string> } | null>(null);
  const [sla, setSla] = useState<Record<string, number> | null>(null);
  const [m, setM] = useState<{ k: string; t: string } | null>(null);
  const load = () => api<NonNullable<typeof d>>("/api/workflow/board").then((r) => { setD(r); setSla(r.sla); });
  useEffect(() => { load(); }, []);
  if (!d || !sla) return null;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(230px, 1fr))", gap: 12 }}>
        {d.columns.map((col) => (
          <section key={col.key} className="card" aria-label={col.title}>
            <h2>{col.title} <span className="mu">({col.claims.length})</span></h2>
            {!col.claims.length && <span className="mu">لا شيء.</span>}
            {col.claims.map((c) => (
              <Link key={c.id} to={`/claims/${c.id}`} className="card" style={{ padding: 10, gap: 4, textDecoration: "none", color: "var(--tx)", borderColor: c.overdue ? "var(--bad)" : undefined }}>
                <span style={{ fontSize: 13 }}>{c.text}</span>
                <span style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
                  <span className={`pill ${c.priority === "urgent" ? "p-bad" : c.priority === "high" ? "p-warn" : "p-n"}`}>{c.priority_ar}</span>
                  {c.assignee && <span className="pill p-n">{c.assignee}</span>}
                  {c.overdue && <span className="pill p-bad">تجاوز المهلة</span>}
                </span>
                {c.due_at && <span className="mu" style={{ fontSize: 11 }}>المهلة {fmt(c.due_at)}</span>}
              </Link>
            ))}
          </section>
        ))}
      </div>
      <section className="card">
        <h2>المهل بالساعات</h2>
        <span className="mu">تبدأ المهلة حين تُسند الشائعة لأحد. يصله تنبيه حين يبقى ربعها، ويصله مع المحرّرين تنبيه حين تنتهي.</span>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "end" }}>
          {Object.entries(d.priorities).map(([k, ar]) => (
            <label key={k} className="fld" style={{ width: 120 }}>{ar}<input className="inp" type="number" min={0.25} step={0.25} value={sla[k]} disabled={!can("system.manage")}
              onChange={(e) => setSla({ ...sla, [k]: Number(e.target.value) })} /></label>
          ))}
          {can("system.manage") && <button className="btn sm" onClick={async () => { try { await api("/api/workflow/sla", { method: "PUT", body: sla }); setM({ k: "ok", t: "حُفظت المهل." }); } catch (x) { setM({ k: "err", t: (x as Error).message }); } }}>حفظ</button>}
        </div>
        <Msg m={m} />
      </section>
    </div>
  );
}

// ---------- سجل التصحيحات ----------

type Corr = { id: number; claim_id: number; claim: string; before: { label: string; grade: string }; after: { label: string; grade: string }; reason: string; at: string; public: boolean };

function Corrections() {
  const can = useCan();
  const l = useLoad(() => api<{ corrections: Corr[]; public: boolean }>("/api/corrections"), []);
  const d = l.data;
  const load = l.reload;
  if (!d) return <LoadState l={l} what="سجل التصحيحات" />;
  return (
    <div className="cols">
      <section className="card grow">
        <h2>سجل التصحيحات</h2>
        <span className="mu">كل تعديل لحكم معتمد يُسجَّل هنا بما كان وما صار وسببه.</span>
        {!d.corrections.length && <span className="mu">لا تصحيحات بعد.</span>}
        {d.corrections.map((k) => (
          <div key={k.id} className="row" style={{ alignItems: "flex-start" }}>
            <span className="f"><Link to={`/claims/${k.claim_id}`}>{k.claim}</Link><br />
              <span>كان: <b>{k.before.label}</b> ← صار: <b>{k.after.label}</b></span><br />
              <span className="mu">السبب: {k.reason || "—"} · {fmt(k.at)}</span></span>
            {can("verdicts.approve") && <label className="chk"><input type="checkbox" checked={k.public} onChange={async (e) => { await api(`/api/corrections/${k.id}`, { method: "PUT", body: { public: e.target.checked } }); load(); }} />في الصفحة العامة</label>}
          </div>
        ))}
      </section>
      <section className="card side">
        <h2>الصفحة العامة</h2>
        <span>{d.public ? "مفعّلة" : "مطفأة"}: يفتحها أي أحد دون حساب على <a dir="ltr" href="/public/corrections" target="_blank" rel="noreferrer">/public/corrections</a>، وتعرض الأحكام المصحّحة فقط، دون أسماء الصحفيين ودون أي تقييم للمواقع.</span>
        {can("system.manage") && <button className={`btn sm ${d.public ? "" : "pri"}`} onClick={async () => { await api("/api/corrections/public", { method: "PUT", body: { public: !d.public } }); load(); }}>{d.public ? "أطفئ الصفحة العامة" : "فعّل الصفحة العامة"}</button>}
      </section>
    </div>
  );
}
