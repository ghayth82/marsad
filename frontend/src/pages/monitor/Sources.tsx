import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../../api";
import { matchAr } from "../../lib/arabic";
import { useCan } from "../../session";
import { ExportMenu } from "../../components/ExportMenu";
import { apiDetail, ErrorBox, ResultList, SourceImportPreview, type DetailError, type ImportResult } from "../../components/SmartInput";
import { agoAr, countAr, durationAr, fmtDateTimeAr, W } from "../../lib/i18n";

type Src = { id: number; url: string; kind: string; kind_ar: string; read_url: string; title: string; tags: string[]; check_minutes: number;
  active: boolean; status: "new" | "ok" | "error" | "paused"; last_checked_at: string | null; last_item_at: string | null; last_error: string; silent: boolean; checking?: boolean };
type Outlet = { id: number; name: string; kind: string; country: string; website: string; logo_url: string; tags: string[]; items: number; sources: Src[];
  official_status?: { verified: boolean; why?: string } | null };
// بلد الموقع يحدد توقيت وقت النشر الظاهر في صفحاته («21:45 بتوقيت مصر»)
const COUNTRY_BY_TLD: Record<string, string> = { eg: "مصر", sa: "السعودية", ae: "الإمارات", qa: "قطر", kw: "الكويت", bh: "البحرين", om: "سلطنة عُمان",
  iq: "العراق", lb: "لبنان", sy: "سوريا", ps: "فلسطين", tr: "تركيا", ma: "المغرب", dz: "الجزائر", tn: "تونس", ly: "ليبيا", sd: "السودان" };
import { COUNTRIES } from "../../lib/countries";

type Disc = { url: string; kind: string; read_url: string; title: string; outlet_name: string; logo_url: string; social: { platform: string; url: string; existing?: boolean }[]; note?: string;
  duplicate?: { source_id: number; outlet_id: number; title: string; outlet: string } };
const KIND_READ: Record<string, string> = { rss: "خلاصة الأخبار", sitemap: "خريطة الموقع", page: "متابعة صفحة الموقع", telegram: "قناة تيليغرام", youtube: "قناة يوتيوب", social: "منصة تواصل" };

// الأسماء نفسها في التصدير ولوحة الرئيسية والتقارير: «متوقف» لخطأ، «موقوف يدويًا» لما أوقفه المحرر
const STATUS: Record<Src["status"], [string, string]> = { ok: ["p-ok", "يعمل"], error: ["p-bad", "متوقف"], paused: ["p-n", "موقوف يدويًا"], new: ["p-warn", "بانتظار أول فحص"] };
/** «تُقرأ من خلاصة الأخبار» بدل المصطلح التقني. */
// أنواع الجهات كما في الخادم (api/sources.py OUTLET_KINDS)
const OUTLET_KINDS: Record<string, string> = { news: "موقع إخباري", official: "جهة رسمية", party: "حزب", public_figure: "شخصية عامة",
  institution: "مؤسسة", factcheck: "منصة تحقق", channel: "قناة أو حساب على منصة", suspect: "نراقبه (مشبوه)", other: "أخرى" };
const readHow = (s: { kind: string; kind_ar: string }) => (s.kind === "rss" || s.kind === "sitemap" ? `تُقرأ من ${s.kind_ar}` : s.kind_ar);
const PAGE = 300; // أول دفعة تظهر فورًا، والباقي يُحمَّل بعدها على دفعات
const AUTO_ALL = 2000; // حتى هذا العدد تُحمَّل كل الجهات في الخلفية؛ أكثر منه: بالطلب («عرض المزيد») والتصفية من الخادم
const SHOW = 50; // ما يُرسم من القائمة في المرة الواحدة («عرض المزيد»)
const PLATFORM: Record<string, string> = { facebook: "فيسبوك", instagram: "إنستغرام", x: "X", tiktok: "تيك توك", telegram: "تيليغرام", youtube: "يوتيوب" };
const OUTLETS = { one: "جهة", two: "جهتان", few: "جهات", many: "جهة", fem: true };
const ago = (iso: string | null) => agoAr(iso);

export function Sources() {
  const can = useCan();
  const manage = can("sources.manage");
  const [outlets, setOutlets] = useState<Outlet[]>([]);
  const [total, setTotal] = useState<number | null>(null);
  const [params] = useSearchParams();
  const [filter, setFilter] = useState(params.get("q") ?? "");
  const [visible, setVisible] = useState(SHOW);
  const openOutlet = Number(params.get("outlet")) || 0;
  const [msg, setMsg] = useState<{ kind: "ok" | "err" | "warn"; text: string } | null>(null);
  const gen = useRef(0);
  type Page = { total: number; outlets: Outlet[] };
  // آلاف الجهات: الدفعة الأولى تظهر فورًا، ثم البقية على دفعات (التصفية تعمل على ما وصل). أكثر من AUTO_ALL جهة
  // (5000 جهة كانت 3.6 ميغابايت تُنزَّل كلها): لا تُحمَّل البقية إلا بطلب، والتصفية تسأل الخادم.
  const loaded = useRef(0);
  const load = useCallback(async (upTo?: number) => {
    const g = ++gen.current;
    try {
      let got: Outlet[] = [];
      let off = 0;
      for (;;) {
        const r = await api<Page>(`/api/outlets?envelope=1&limit=${off ? 1000 : PAGE}&offset=${off}`);
        if (g !== gen.current) return; // تحميل أحدث بدأ
        got = off ? [...got, ...r.outlets] : r.outlets;
        setOutlets(got); setTotal(r.total); loaded.current = got.length;
        off += r.outlets.length;
        if (off >= r.total || !r.outlets.length) break;
        if (r.total > AUTO_ALL && off >= (upTo ?? PAGE)) break; // البقية بالطلب
      }
    } catch (e) { setMsg({ kind: "err", text: (e as Error).message }); }
  }, []);
  const more = async () => {  // الدفعة التالية (1000) حين تكثر الجهات
    try {
      const r = await api<Page>(`/api/outlets?envelope=1&limit=1000&offset=${loaded.current}`);
      setOutlets((cur) => { const ids = new Set(cur.map((o) => o.id)); const next = [...cur, ...r.outlets.filter((o) => !ids.has(o.id))]; loaded.current = next.length; return next; });
      setTotal(r.total);
    } catch (e) { setMsg({ kind: "err", text: (e as Error).message }); }
  };
  // التصفية والجهات لم تُحمَّل كلها: يُسأل الخادم (الاسم والموقع والروابط والوسوم) وتُضاف النتائج إلى القائمة
  useEffect(() => {
    if (!filter.trim() || total == null || loaded.current >= total) return;
    const t = setTimeout(() => {
      api<Page>(`/api/outlets?envelope=1&limit=200&q=${encodeURIComponent(filter.trim())}`).then((r) => {
        setOutlets((cur) => { const ids = new Set(cur.map((o) => o.id)); return [...cur, ...r.outlets.filter((o) => !ids.has(o.id))]; });
      }).catch(() => {});
    }, 350);
    return () => clearTimeout(t);
  }, [filter, total]);
  /** تحديث جهات بعينها (بعد تعديل أو أثناء الفحص) دون إعادة القائمة كلها. */
  const refresh = useCallback(async (ids: number[]) => {
    if (!ids.length) return;
    const r = await api<Page>(`/api/outlets?envelope=1&ids=${ids.join(",")}`);
    const by = new Map(r.outlets.map((o) => [o.id, o]));
    setOutlets((all) => all.map((o) => by.get(o.id) ?? o));
  }, []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { setVisible(SHOW); }, [filter]);
  // ما دام مصدر يُفحص: تحديث جهاته كل 4 ثوانٍ فتظهر المواد والحالة تباعًا
  const checkingIds = outlets.filter((o) => o.sources.some((s) => s.checking)).map((o) => o.id).join(",");
  useEffect(() => {
    if (!checkingIds) return;
    const t = setInterval(() => { refresh(checkingIds.split(",").map(Number)).catch(() => {}); }, 4000);
    return () => clearInterval(t);
  }, [checkingIds, refresh]);
  const run = async (fn: () => Promise<unknown>, ok: string, only?: number) => {
    setMsg(null);
    try { await fn(); await (only ? refresh([only]) : load(loaded.current)); setMsg({ kind: "ok", text: ok }); } catch (e) { setMsg({ kind: "err", text: (e as Error).message }); }
  };
  const all = outlets.flatMap((o) => o.sources);
  const shown = outlets.filter((o) => (!openOutlet || filter || o.id === openOutlet)
    && (!filter || matchAr([o.name, ...o.tags, ...o.sources.flatMap((s) => [s.url, s.title ?? ""])].join(" "), filter)))
    .sort((a, b) => a.name.localeCompare(b.name, "ar", { numeric: true }));

  return (
    <div className="cols">
      <div className="grow">
        {manage && total === 0 && <EmptyStart onDone={(t) => { load(); setMsg({ kind: "ok", text: t }); }} />}
        {manage ? <PasteLink onAdded={(t) => { load(); setMsg({ kind: "ok", text: t }); }} />
          : <div className="msg warn" role="note">إضافة المصادر يقوم بها المحرّر؛ اطلبها منه.</div>}
        {msg && <div className={`msg ${msg.kind}`} role="status">{msg.text}</div>}
        <section className="card">
          <div style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "center" }}>
            <h2 style={{ flex: 1 }}>الجهات ومصادرها {outlets.length ? `(${countAr(total ?? outlets.length, OUTLETS)} · ${countAr(all.length, W.source)})` : <span className="mu" style={{ fontSize: 15, fontWeight: 400 }}>— لم تُضف مصادر بعد</span>}</h2>
            {outlets.length > 0 && <ExportMenu dataset="sources" />}
            <input className="inp" style={{ width: 220, height: 36 }} placeholder="تصفية بالاسم أو الوسم" value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="تصفية" />
          </div>
          {!outlets.length && <span className="mu">لا توجد مصادر بعد. الصق رابطًا أعلاه، أو أضف القائمة المقترحة.</span>}
          {total != null && outlets.length < total && (total <= AUTO_ALL
            ? <span className="mu" role="status">تُحمَّل بقية الجهات… ({outlets.length} من {total})</span>
            : <span className="mu" role="status" data-sources-partial>تظهر {outlets.length} من {total} جهة. اكتب في «تصفية» يبحث في كل الجهات، أو{" "}
                <button type="button" className="btn sm" onClick={more}>حمّل 1000 أخرى</button></span>)}
          {shown.slice(0, visible).map((o) => <OutletRow key={o.id} o={o} manage={manage} initiallyOpen={o.id === openOutlet} run={run} />)}
          {shown.length > visible && (
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <span className="mu">تظهر {visible} من {shown.length}. اكتب في «تصفية» للوصول أسرع.</span>
              <button type="button" className="btn sm" onClick={() => setVisible((v) => v + 200)}>عرض المزيد</button>
            </div>)}
        </section>
      </div>
      <div className="side">
        <section className="card">
          <h2>حالة الرصد</h2>
          {(["ok", "error", "new", "paused"] as const).map((k) => (
            <div key={k} className="row"><span className="f">{STATUS[k][1]}</span><span className={`pill ${STATUS[k][0]}`}>{all.filter((s) => s.status === k).length}</span></div>
          ))}
        </section>
        {manage && <ImportExport onDone={(t) => { load(); setMsg({ kind: "ok", text: t }); }} />}
      </div>
    </div>
  );
}

/** صف جهة: الملخص دائمًا، والتفاصيل (الجدول وقائمة البلد) تُرسم حين تُفتح فقط، فتبقى الصفحة خفيفة مع آلاف الجهات. */
export function OutletRow({ o, manage, initiallyOpen, run }: { o: Outlet; manage: boolean; initiallyOpen: boolean;
  run: (fn: () => Promise<unknown>, ok: string, only?: number) => Promise<void> }) {
  const [open, setOpen] = useState(initiallyOpen);
  return (
    <details className="row" style={{ display: "block" }} open={initiallyOpen || undefined} onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary style={{ cursor: "pointer", display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
        <b>{o.name}</b>
        {o.country ? <span className="mu">{o.country}</span> : <span className="pill p-warn" title="يُفترض توقيت عمّان لوقت النشر">البلد غير محدد</span>}
        {o.kind === "factcheck" && <span className="pill p-ac" title="حكمها مصدر ثانوي: «مؤشر قوي» على الأكثر" data-outlet-factcheck>منصة تحقق</span>}
        {o.kind === "suspect" && <span className="pill p-bad" title="نتابعه لأنه مشبوه: ليس موقعًا معروفًا ولا رسميًا، ولا يدخل مقارنات التقييم">نراقبه (مشبوه)</span>}
        {o.official_status && !o.official_status.verified && <span className="pill p-warn" data-official-pending title={o.official_status.why}>جهة رسمية بانتظار التوثيق</span>}
        {o.tags.map((t) => <span key={t} className="pill p-n">{t}</span>)}
        <span className="mu">· {countAr(o.items, { ...W.item, zero: "لا أخبار بعد" })}</span>
        {o.sources.map((s) => <span key={s.id} className={`pill ${s.status === "ok" ? "p-n" : STATUS[s.status][0]}`} title={`${readHow(s)} · ${STATUS[s.status][1]}`}>{s.kind_ar}{s.status !== "ok" ? ` · ${STATUS[s.status][1]}` : ""}</span>)}
      </summary>
      {open && (<>
        {manage && (
          <label className="fld" style={{ maxWidth: 360, marginTop: 8 }}>نوع الجهة
            <select className="inp" aria-label={`نوع ${o.name}`} value={o.kind} onChange={(e) => run(() => api(`/api/outlets/${o.id}`, { method: "PUT", body: { name: o.name, kind: e.target.value, country: o.country, website: o.website, tags: o.tags } }), `حُفظ نوع «${o.name}»: ${OUTLET_KINDS[e.target.value] ?? e.target.value}.`, o.id)}>
              {Object.entries(OUTLET_KINDS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              {!(o.kind in OUTLET_KINDS) && <option value={o.kind}>{o.kind}</option>}
            </select>
            {o.kind === "factcheck" && <span className="mu">حكم منصة تحقق أخرى مصدر ثانوي و«مؤشر قوي» على الأكثر: ارجع إلى مصادرها الأولية.</span>}
            {o.official_status && !o.official_status.verified && <span className="mu">بانتظار التوثيق: {o.official_status.why}. لا تُعدّ مصدرًا أوليًا حتى يوثّقها محرّر.</span>}
          </label>
        )}
        {o.official_status && !o.official_status.verified && manage && (
          <button className="btn sm" style={{ marginTop: 8 }} title="للمحرّر الذي يملك صلاحية الاعتماد" onClick={() => run(() => api(`/api/outlets/${o.id}/verify-official`, { method: "POST" }), `وُثّقت «${o.name}» جهة رسمية.`, o.id)}>وثّق الجهة (تأكدتُ من موقعها)</button>
        )}
        {manage && (
          <label className="fld" style={{ maxWidth: 360, marginTop: 8 }}>بلد الموقع: يُقرأ وقت النشر الظاهر في صفحاته بتوقيته
            <select className="inp" aria-label={`بلد ${o.name}`} value={o.country || ""} onChange={(e) => run(() => api(`/api/outlets/${o.id}`, { method: "PUT", body: { name: o.name, kind: o.kind, country: e.target.value, website: o.website, tags: o.tags } }), `حُفظ بلد «${o.name}»: ${e.target.value || "غير محدد"}.`, o.id)}>
              <option value="">غير محدد (يُفترض توقيت عمّان)</option>
              {COUNTRIES.map((c) => <option key={c} value={c}>{c}</option>)}
              {o.country && o.country !== "دولي" && !COUNTRIES.includes(o.country) && <option value={o.country}>{o.country}</option>}
              <option value="دولي">دولي</option>
            </select>
          </label>
        )}
        <div className="tw" style={{ marginTop: 8 }}>
          <table>
            <thead><tr><th>المصدر</th><th>الحالة</th><th>آخر فحص</th><th>آخر خبر</th><th>التواتر</th>{manage && <th></th>}</tr></thead>
            <tbody>{o.sources.map((s) => (
              <tr key={s.id}>
                <td>{readHow(s)}<br /><a href={s.url} target="_blank" rel="noreferrer noopener" dir="ltr" className="mu">{s.url.length > 60 ? s.url.slice(0, 60) + "…" : s.url}</a></td>
                <td>{s.checking ? <span className="pill p-warn">جارٍ الفحص…</span> : s.status === "new" && s.last_error ? <span className="pill p-bad">تعذّر أول فحص</span>
                  : <span className={`pill ${STATUS[s.status][0]}`}>{STATUS[s.status][1]}</span>}
                  {s.silent && <><br /><span className="pill p-warn">لا أخبار جديدة منذ مدة</span></>}
                  {s.last_error && <details className="mu" style={{ color: "var(--bad)", fontSize: 13 }}><summary>{s.status === "error" ? "لماذا توقف؟" : s.status === "new" ? "لماذا لم يُفحص؟" : s.status === "ok" ? "آخر فحص لم يكتمل" : "آخر فحص لم ينجح"}</summary>{s.last_error}</details>}</td>
                <td title={fmtDateTimeAr(s.last_checked_at)}>{ago(s.last_checked_at)}</td>
                <td title={fmtDateTimeAr(s.last_item_at)}>{ago(s.last_item_at)}</td>
                <td>{manage ? (
                  <select className="inp" style={{ height: 30, width: 110 }} value={s.check_minutes} aria-label="تواتر الفحص"
                    onChange={(e) => run(() => api(`/api/sources/${s.id}`, { method: "PUT", body: { check_minutes: Number(e.target.value) } }), "حُفظ التواتر.", o.id)}>
                    {[5, 15, 30, 60, 180, 720, 1440].map((m) => <option key={m} value={m}>{m < 60 ? countAr(m, W.minute) : countAr(m / 60, W.hour)}</option>)}
                  </select>) : durationAr(s.check_minutes / 60)}</td>
                {manage && <td style={{ whiteSpace: "nowrap" }}>
                  <button className="btn sm" disabled={s.checking} onClick={() => run(async () => {
                    const r = await api<{ already?: boolean }>(`/api/sources/${s.id}/check`, { method: "POST" });
                    return r;
                  }, "بدأ الفحص. قد يستغرق فحص موقع كامل بضع دقائق، وتظهر الأخبار هنا وفي الرصد المباشر تباعًا.", o.id)}>{s.checking ? "يُفحص…" : "افحص الآن"}</button>{" "}
                  {s.active ? <button className="btn sm" onClick={() => run(() => api(`/api/sources/${s.id}`, { method: "DELETE" }), "أُوقف رصد المصدر؛ الأخبار المرصودة باقية.", o.id)}>إيقاف</button>
                    : <button className="btn sm" onClick={() => run(() => api(`/api/sources/${s.id}`, { method: "PUT", body: { active: true } }), "استؤنف الرصد.", o.id)}>استئناف</button>}
                </td>}
              </tr>))}
            </tbody>
          </table>
        </div>
      </>)}
    </details>
  );
}

function PasteLink({ onAdded }: { onAdded: (t: string) => void }) {
  const [url, setUrl] = useState("");
  const [d, setD] = useState<Disc | null>(null);
  const [name, setName] = useState("");
  const [country, setCountry] = useState("الأردن");
  const [tags, setTags] = useState("");
  const [also, setAlso] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<DetailError | null>(null);
  const tagList = () => tags.split(/[،,]/).map((t) => t.trim()).filter(Boolean);
  const check = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null); setD(null); setBusy(true);
    try {
      const x = await apiDetail<Disc>("/api/sources/discover", { method: "POST", body: { url } });
      setD(x); setName(x.outlet_name); setCountry(COUNTRY_BY_TLD[new URL(x.url).hostname.split(".").pop() ?? ""] ?? "الأردن"); setAlso(x.social.filter((s) => (s.platform === "telegram" || s.platform === "youtube") && !s.existing).map((s) => s.url));
    } catch (x) { setErr(x as DetailError); } finally { setBusy(false); }
  };
  const force = async () => {
    setBusy(true);
    try {
      const r = await apiDetail<{ source: { title: string } }>("/api/sources/force", { method: "POST", body: { url: err?.data?.url || url, tags: tagList() } });
      setErr(null); setUrl("");
      onAdded(`أُضيف «${r.source.title}» دون فحص. سيحاول الرصد قراءته بانتظام، وتظهر حالته في الجدول.`);
    } catch (x) { setErr(x as DetailError); } finally { setBusy(false); }
  };
  const add = async (confirm_lookalike = false) => {
    if (!d) return;
    setErr(null); setBusy(true);
    try {
      const r = await apiDetail<{ also: unknown[]; skipped?: { url: string; reason: string }[] }>("/api/sources", { method: "POST", body: { url: d.url, outlet_name: name, country, tags: tagList(), also, confirm_lookalike } });
      setD(null); setUrl(""); setTags("");
      onAdded(`أُضيف المصدر${r.also.length ? ` و${countAr(r.also.length, { one: "صفحة", two: "صفحتان", few: "صفحات", many: "صفحة", fem: true })} من صفحاته` : ""}، وبدأ رصده الآن.` +
        (r.skipped?.length ? ` لم يُضف منها (${r.skipped.length}): ${r.skipped.map((x) => `${x.url} (${x.reason})`).join("، ")}` : ""));
    } catch (x) { setErr(x as DetailError); } finally { setBusy(false); }
  };
  return (
    <section className="card">
      <h2>الصق الرابط</h2>
      <form onSubmit={check} style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <input className="inp" style={{ flex: "1 1 320px" }} dir="ltr" value={url} onChange={(e) => setUrl(e.target.value)} aria-label="رابط المصدر"
          placeholder="الصق رابط موقع أو قناة أو حساب" />
        <button className="btn pri" disabled={!url.trim() || busy}>{busy && !d ? "جارٍ الفحص…" : "افحص الرابط"}</button>
      </form>
      <span className="mu" style={{ fontSize: 13 }}>موقع إخباري، أو قناة تيليغرام أو يوتيوب، أو حساب على X أو فيسبوك أو إنستغرام أو تيك توك (يكفي ‎@الاسم).</span>
      <ErrorBox err={err} onForce={force} />
      {!!err?.data?.lookalikes && d && <div className="row" data-lookalike><button className="btn sm danger" onClick={() => add(true)}>أعرف ذلك، أضِفه للرصد</button>
        <span className="mu">يُرصد كالمعتاد، ولا يُعدّ موقعًا معروفًا. إن كان مقلِّدًا اختر له نوع «نراقبه (مشبوه)».</span></div>}
      {d?.duplicate && (
        <div className="msg warn" role="alert">هذا المصدر مضاف من قبل: «{d.duplicate.title}»{d.duplicate.outlet ? ` (${d.duplicate.outlet})` : ""}.{" "}
          <Link to={`/sources?outlet=${d.duplicate.outlet_id}`}>افتحه في المصادر</Link></div>
      )}
      {d && (
        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <div className="row">
            {d.logo_url && <img src={d.logo_url} alt="" width={40} height={40} style={{ borderRadius: 8, objectFit: "contain", background: "#fff" }} />}
            <span className="f"><b>{d.title}</b><br /><span className="mu">طريقة القراءة: {KIND_READ[d.kind] ?? d.kind}</span></span>
          </div>
          {d.note && <div className="msg warn">{d.note}</div>}
          <label className="fld">اسم الجهة<input className="inp" value={name} onChange={(e) => setName(e.target.value)} /></label>
          <label className="fld">بلد الموقع (لقراءة وقت النشر بتوقيته)
            <select className="inp" aria-label="بلد الموقع" value={country} onChange={(e) => setCountry(e.target.value)}>
              {COUNTRIES.map((c) => <option key={c} value={c}>{c}</option>)}
              <option value="دولي">دولي أو غير محدد (يُفترض توقيت عمّان)</option>
            </select>
          </label>
          <label className="fld">وسوم (مفصولة بفاصلة)<input className="inp" value={tags} onChange={(e) => setTags(e.target.value)} placeholder="محلي، رسمي" /></label>
          {!!d.social.length && (
            <fieldset style={{ border: "none", padding: 0, margin: 0 }}>
              <legend className="mu">صفحات الجهة المكتشفة: أضفها للجهة نفسها</legend>
              <div className="tabs">{d.social.map((s) => (
                <label key={s.url} className="chk"><input type="checkbox" checked={also.includes(s.url)} disabled={s.existing} onChange={(e) => setAlso(e.target.checked ? [...also, s.url] : also.filter((x) => x !== s.url))} />
                  {PLATFORM[s.platform] ?? s.platform} <bdi className="mu" dir="ltr">{s.url.replace(/^https:\/\/[^/]+/, "")}</bdi>{["facebook", "instagram", "x", "tiktok"].includes(s.platform) && <span className="mu"> (تنتظر المزوّد)</span>}{s.existing && <span className="mu"> (مضاف من قبل)</span>}</label>
              ))}</div>
            </fieldset>
          )}
          <div><button className="btn pri" disabled={busy || !!d.duplicate} onClick={() => add()}>إضافة وبدء الرصد</button></div>
        </div>
      )}
    </section>
  );
}

/** قائمة فارغة: بطاقة واحدة بخيارين بدل عدّادات أصفار، فيعرف المبتدئ من أين يبدأ. */
function EmptyStart({ onDone }: { onDone: (t: string) => void }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  return (
    <section className="card" aria-labelledby="es-h" data-sources-empty>
      <h2 id="es-h">ابدأ بمصادرك</h2>
      <span className="mu">لا مصادر بعد، فلا يُرصد شيء. أضف القائمة المقترحة بضغطة (50 مصدرًا أردنيًا وعربيًا ودوليًا ومنصات تحقق)، أو الصق رابط موقع أو قناة.</span>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <button type="button" className="btn pri" disabled={busy} onClick={async () => {
          setBusy(true); setErr("");
          try { const r = await api<{ added: number }>("/api/sources/seed", { method: "POST" }); onDone(r.added ? `أُضيف ${countAr(r.added, W.source)}.` : "القائمة المقترحة مضافة من قبل."); }
          catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
        }}>{busy ? "تُضاف…" : "أضف القائمة المقترحة (50)"}</button>
        <button type="button" className="btn" onClick={() => { const el = document.querySelector<HTMLInputElement>(`input[aria-label="رابط المصدر"]`); el?.focus(); el?.scrollIntoView?.({ block: "center" }); }}>الصق رابطًا</button>
      </div>
      {err && <div className="msg err" role="alert">{err}</div>}
    </section>
  );
}

function ImportExport({ onDone }: { onDone: (t: string) => void }) {
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [paste, setPaste] = useState("");
  const [pasted, setPasted] = useState("");
  const [seedRes, setSeedRes] = useState<ImportResult | null>(null);
  const seed = async () => {
    setErr(""); setBusy(true); setSeedRes(null);
    try { const r = await api<ImportResult>("/api/sources/seed", { method: "POST" }); setSeedRes(r); onDone(r.added ? `أُضيف ${countAr(r.added, W.source)}.` : "لم يُضف أي مصدر: القائمة المقترحة مضافة من قبل."); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const finished = (r: ImportResult) => onDone(r.added ? `أُضيف ${countAr(r.added, W.source)} من القائمة.` : "لم يُضف أي مصدر من القائمة.");
  return (
    <section className="card">
      <h2>استيراد وتصدير</h2>
      <button className="btn" disabled={busy} onClick={seed}>إضافة القائمة المقترحة (50 مصدرًا)</button>
      <span className="mu">أردنية وعربية ودولية ومنصات تحقق وتغطية إعلامية عالمية. تعدّلها أو توقف ما لا تريده.</span>
      {seedRes && <ResultList r={seedRes} />}
      <label className="btn" style={{ cursor: "pointer" }} tabIndex={0} role="button"
        onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.currentTarget.querySelector("input")?.click(); } }}>استيراد قائمة (Excel أو CSV أو نص)
        <input type="file" tabIndex={-1} accept=".csv,.tsv,.txt,.xlsx,.xlsm,text/csv,text/plain" className="sr" aria-label="ملف قائمة المصادر"
          onChange={(e) => { setPasted(""); setFile(e.target.files?.[0] ?? null); e.target.value = ""; }} />
      </label>
      <span className="mu">أي جدول فيه عمود للروابط («الرابط»)، ومعه إن شئت «الجهة» و«النوع» و«الوسوم». أو رابط واحد في كل سطر. يكتشف البرنامج طريقة قراءة كل موقع بعد الإضافة.</span>
      <details>
        <summary className="mu" style={{ cursor: "pointer" }}>أو الصق قائمة روابط</summary>
        <textarea className="inp" rows={4} style={{ height: "auto", padding: 8, marginTop: 6 }} dir="ltr" value={paste} onChange={(e) => setPaste(e.target.value)} aria-label="قائمة روابط" placeholder={"alghad.com\nhttps://t.me/channel\n@name"} />
        <button className="btn sm" style={{ marginTop: 6 }} disabled={!paste.trim()} onClick={() => { setFile(null); setPasted(paste); }}>عاين القائمة</button>
      </details>
      {(file || pasted) && (
        <div className="dialog-back" onClick={(e) => { if (e.target === e.currentTarget) { setFile(null); setPasted(""); } }}
          onKeyDown={(e) => { if (e.key === "Escape") { setFile(null); setPasted(""); } }}>
          <div className="dialog import-dialog" role="dialog" aria-modal="true" aria-label="استيراد المصادر">
            <h2>استيراد المصادر{file ? `: ${file.name}` : ""}</h2>
            <SourceImportPreview file={file} text={pasted} onDone={finished} />
            <div className="dialog-actions"><button type="button" className="btn" onClick={() => { setFile(null); setPasted(""); }}>إغلاق</button></div>
          </div>
        </div>
      )}
      <a className="btn" href="/api/sources/export">تصدير للنقل إلى جهاز آخر (CSV)</a>
      {err && <div className="msg err">{err}</div>}
    </section>
  );
}
