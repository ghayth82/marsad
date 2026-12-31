import { Estimate, type Est } from "../../components/Estimate";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { fmtPublished } from "../../lib/time";
import { countAr, dayStart, fmtDateTimeAr, W } from "../../lib/i18n";
import { DockedReader, useDockedReader, useReader } from "../../components/Reader";
import { SplitPane } from "../../ui/SplitPane";
import { ExportMenu } from "../../components/ExportMenu";
import { useOnReconnect } from "../../ui/LoadState";
import { api } from "../../api";
import { visibleInterval } from "../../lib/visible";
import { useCan } from "../../session";

type It = { id: number; url: string; title: string; excerpt: string; source_title: string; source_kind: string; published_at: string | null; published_date_only?: boolean; published_tz?: string; published_tz_label?: string; published_tz_assumed?: boolean;
  captured_at: string; status: "live" | "edited" | "deleted"; version: number; media: { type: string; url: string }[]; author: string;
  worthiness?: number; reasons?: string[]; harm?: number; harm_reasons?: string[]; why_top?: string[]; reach?: number; in_campaign?: boolean; estimate?: Est | null; harm_estimate?: Est | null };
type Status = { sources: number; ok: number; error: number; items_24h: number; captured_24h?: number; edited_24h: number; deleted_24h: number; items_total: number };

/** الفترات السريعة: من بداية اليوم بتوقيت الجهاز. */
const PERIODS: { key: string; label: string; range: () => [Date | null, Date | null] }[] = [
  { key: "today", label: "اليوم", range: () => [dayStart(0), null] },
  { key: "yesterday", label: "أمس", range: () => [dayStart(1), dayStart(0)] },
  { key: "week", label: "هذا الأسبوع", range: () => [dayStart(6), null] },
  { key: "", label: "الكل", range: () => [null, null] },
];

export function Live() {
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState(params.get("q") ?? "");
  const [status, setStatus] = useState(params.get("status") ?? "");
  const period = params.get("d") ?? "";
  /** الفترة والترتيب حسب تاريخ النشر (الافتراضي؛ وإن لم يُعلن فتاريخ الرصد) أو حسب تاريخ الرصد. */
  const worthy = params.get("by") === "worthy";  // «الأجدر بالتحقق»: ترتيب بقواعد ظاهرة (رقم، جهة رسمية…)، لا حكم على الصحة
  const by = params.get("by") === "captured" || worthy ? "captured" : "published";
  const [data, setData] = useState<{ total: number; total_capped?: boolean; engine: string; items: It[] } | null>(null);
  const [err, setErr] = useState("");
  const [st, setSt] = useState<Status | null>(null);
  const reader = useReader();
  const docked = useDockedReader();
  const can = useCan();
  const load = useCallback(async () => {
    const p = new URLSearchParams({ limit: "60" });
    if (params.get("q")) p.set("q", params.get("q")!);
    if (params.get("status")) p.set("status", params.get("status")!);
    if (params.get("by") === "captured") p.set("by", "captured");
    const [from, to] = (PERIODS.find((x) => x.key === (params.get("d") ?? "")) ?? PERIODS[3]).range();
    if (from) p.set("date_from", from.toISOString());
    if (to) p.set("date_to", to.toISOString());
    try {
      if (worthy) p.delete("by");
      setData(await api(`${worthy ? "/api/worthy-items" : "/api/items"}?${p}`));
      setErr("");
    } catch (e) {
      setErr(`تعذّر تحميل الأخبار: ${(e as Error).message}. ستُعاد المحاولة تلقائيًا خلال لحظات.`);
    }
    api<Status>("/api/monitor/status").then(setSt).catch(() => {});
  }, [params]);
  useEffect(() => visibleInterval(load, 20000), [load]);  // تبويب في الخلفية أو نافذة مخفية: لا طلبات
  useOnReconnect(() => { if (err) load(); });  // عادت الشبكة: الأخبار تُحمَّل فورًا لا بعد 20 ثانية

  /** يغيّر مرشّحًا ويُبقي الباقي (والقارئ المفتوح) كما هو. */
  const setParam = (k: string, v: string) => {
    const p = new URLSearchParams(params);
    if (v) p.set(k, v); else p.delete(k);
    setParams(p);
  };
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const p = new URLSearchParams(params);
    if (q) p.set("q", q); else p.delete("q");
    if (status) p.set("status", status); else p.delete("status");
    p.delete("item");
    setParams(p);
  };
  const query = params.get("q") ?? "";
  const count = data ? `${data.total_capped ? "أكثر من " : ""}${countAr(data.total, W.item)}` : "";

  const list: ReactNode = (
    <div className="grow live-list">
      <form className="card live-filter" onSubmit={submit}>
        <div className="live-filter-row">
          <input className="inp" style={{ flex: "1 1 260px" }} type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="ابحث في كل ما رُصد (كل أشكال الكلمة)" aria-label="بحث في الأخبار" />
          <select className="inp" style={{ width: 170 }} value={status} onChange={(e) => setStatus(e.target.value)} aria-label="الحالة">
            <option value="">كل الأخبار</option><option value="edited">عُدّلت بعد النشر</option><option value="deleted">حُذفت</option>
          </select>
          <button className="btn pri">بحث</button>
        </div>
        <div className="live-filter-row">
          <div className="chips" role="group" aria-label="الفترة">
            {PERIODS.map((x) => (
              <button key={x.key || "all"} type="button" className={`chip${period === x.key ? " on" : ""}`} aria-pressed={period === x.key}
                onClick={() => setParam("d", x.key)}>{x.label}</button>
            ))}
          </div>
          <div className="chips" role="group" aria-label="الترتيب والفترة حسب">
            <span className="mu live-by-l">حسب:</span>
            <button type="button" className={`chip${by === "published" && !worthy ? " on" : ""}`} aria-pressed={by === "published" && !worthy}
              onClick={() => setParam("by", "")} title="وقت النشر كما يعلنه الموقع؛ وإن لم يُعلن فوقت الرصد">تاريخ النشر</button>
            <button type="button" className={`chip${by === "captured" && !worthy ? " on" : ""}`} aria-pressed={by === "captured" && !worthy}
              onClick={() => setParam("by", "captured")} title="الوقت الذي رصد فيه البرنامج الخبر">تاريخ الرصد</button>
            <button type="button" className={`chip${worthy ? " on" : ""}`} aria-pressed={worthy} data-worthy-sort
              onClick={() => setParam("by", "worthy")} title="ما يمكن فحصه (رقم، جهة رسمية، حكم مطلق) × «خطر محتمل» (صحة، أطفال، مال، سلامة، تحريض) × الانتشار أولًا: أين يوجد ما يُفحص، لا ما هو كاذب">الأجدر بالتحقق</button>
          </div>
          <span style={{ flex: 1 }} />
          {data && <span className="mu live-count" aria-live="polite">{count}</span>}
          {/* لا «تصدير» لقائمة فارغة */}
          {!(data && !data.items.length) && <span className="live-export"><ExportMenu dataset="items" params={{ q: query || undefined }} status={params.get("status") ?? ""} /></span>}
        </div>
      </form>
      <section className="card">
        <h2>تدفّق الأخبار</h2>
        {err && <div className="msg err">{err}</div>}
        {data && !data.items.length && (query || period || params.get("status") ? (
          <div className="empty"><span>{query ? `لا نتائج لـ«${query}» في هذه الفترة. جرّب كلمة أخرى أو اختر «الكل».`
            : !period && params.get("status") === "edited" ? "لا أخبار عدّلتها مواقعها بعد. يعيد البرنامج فحص الأخبار الحديثة كل ساعتين في أول يومين، فتظهر هنا حين تُعدَّل."
            : !period && params.get("status") === "deleted" ? "لا أخبار حذفتها مواقعها بعد."
            : by === "published" ? "لا أخبار نُشرت في هذه الفترة. اختر «الكل»، أو «حسب: تاريخ الرصد» لترى ما رُصد فيها." : "لم يُرصد شيء في هذه الفترة. اختر «الكل» لترى كل ما رُصد."}</span></div>
        ) : (
          <div className="empty">
            <span>لا أخبار بعد. الأخبار تأتي من المصادر التي يتابعها الفريق.</span>
            {can("sources.manage") ? <Link className="btn pri" to="/sources">أضف مصدرًا</Link> : <span>اطلب من المحرّر أو المدير إضافة مصادر.</span>}
          </div>
        ))}
        {data?.items.map((i) => (
          <div key={i.id} className={`row clickable${reader.id === i.id ? " on" : ""}`}
            onClick={() => reader.open(i.id)} onKeyDown={(e) => e.key === "Enter" && reader.open(i.id)} tabIndex={0} role="button" aria-pressed={reader.id === i.id}>
            <span className="f"><b className="clamp2" dir="auto">{i.title || "(دون عنوان)"}</b><span className="mu">{i.source_title} · {by === "captured"
              ? <>رُصد {fmtDateTimeAr(i.captured_at)}{i.published_at ? <small> · نُشر {fmtPublished(i.published_at, i.published_date_only, i, true)}</small> : null}</>
              : <>{i.published_at ? <>نُشر {fmtPublished(i.published_at, i.published_date_only, i, true)}</> : <>رُصد {fmtDateTimeAr(i.captured_at)} (وقت النشر غير معلن)</>}{i.published_at && <small> · رُصد {fmtDateTimeAr(i.captured_at)}</small>}</>}</span></span>
            {worthy && !!i.reasons?.length && <span className="worthy-why" style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>{i.reasons.slice(0, 3).map((r) => <span key={r} className="pill p-ac">{r}</span>)}</span>}
            {worthy && !!i.harm_reasons?.length && <span className="pill p-warn" data-harm title="الضرر لو كان الخبر كاذبًا (قواعد ظاهرة)">خطر محتمل: {i.harm_reasons.join("، ")}</span>}
            {worthy && !!i.why_top?.length && <span className="mu" data-why-top style={{ fontSize: 12 }}>لماذا في الأعلى؟ {i.why_top.join(" · ")}</span>}
            {worthy && i.estimate && <span onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()} style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              <Estimate e={i.estimate} compact /><Estimate e={i.harm_estimate} compact /></span>}
            {i.status === "edited" && <span className="pill p-warn">عُدّل ({i.version - 1})</span>}
            {i.status === "deleted" && <span className="pill p-bad">محذوف</span>}
            {i.media.some((m) => m.type === "video") && <span className="pill p-n">فيديو</span>}
          </div>
        ))}
      </section>
    </div>
  );

  const stats = st && (
    <section className="card">
      <h2>آخر 24 ساعة</h2>
      <div className="row"><span className="f">أخبار نُشرت</span><b>{st.items_24h}</b></div>
      {st.captured_24h !== undefined && st.captured_24h !== st.items_24h && <div className="row"><span className="f mu">رُصدت (ومنها أخبار أقدم)</span><b>{st.captured_24h}</b></div>}
      <div className="row"><span className="f">عُدّلت</span><b>{st.edited_24h}</b></div>
      <div className="row"><span className="f">حُذفت</span><b>{st.deleted_24h}</b></div>
      <div className="row"><span className="f">مصادر تعمل</span><span className={`pill ${st.error ? "p-bad" : "p-ok"}`}>{st.sources ? `${st.ok} من ${st.sources}` : "لا مصادر بعد"}{st.error ? ` · بخطأ: ${st.error}` : ""}</span></div>
    </section>
  );

  // شاشة عريضة والقارئ مفتوح: القائمة والقارئ جنبًا إلى جنب، والحد بينهما يُسحب
  if (docked && reader.id) {
    return <SplitPane id="live" first={list} second={<DockedReader />} defaultRatio={0.46} minFirst={380} minSecond={440} label="اسحب لتغيير عرض القائمة والقارئ" />;
  }
  return (
    <div className="cols">
      {list}
      <div className="side" style={{ maxWidth: 520 }}>{stats}</div>
    </div>
  );
}
