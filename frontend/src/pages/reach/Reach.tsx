// الوصول والتفاعل وقدرات تحقق جديدة (25 ديسمبر، الجولة الثالثة):
// «أثر هذا الحكم» على البطاقة، إعدادات «الوصول والتفاعل» عند المدير، «تنبيه مسبق»، «البث الصوتي»، أدوات صور إضافية
// (قارن صورتين، الظل، YouTube، المعالم)، فحوص إضافية ومكبّر في مختبر الصور، و«مواقع يديرها الطرف نفسه؟» في التقييم.
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, apiForm, ApiError } from "../../api";
import { useCan } from "../../session";
import { LoadState, useLoad, useSubmit } from "../../ui/LoadState";
import { DateTimeField } from "../../ui/DateField";
import { countAr, fmtDateAr, fmtDateTimeAr } from "../../lib/i18n";
import { draw, type CardData } from "../claims/ClaimTools";

type M = { k: "ok" | "err" | "warn"; t: string } | null;
const Msg = ({ m }: { m: M }) => (m ? <div className={`msg ${m.k}`} role={m.k === "err" ? "alert" : "status"}>{m.t}</div> : null);
const err = (x: unknown) => ({ k: "err" as const, t: (x as Error).message });
const VIEW = { one: "مشاهدة", two: "مشاهدتان", few: "مشاهدات", many: "مشاهدة", fem: true };
const SHARE = { one: "مشاركة", two: "مشاركتان", few: "مشاركات", many: "مشاركة", fem: true };
const TIP = { one: "بلاغ", two: "بلاغان", few: "بلاغات", many: "بلاغًا" };

/** ينزّل ملفًا من طلب POST (ZIP أو صوت) باسمه العربي من الخادم. */
export async function download(path: string, fallback: string, method = "POST"): Promise<Response> {
  const r = await fetch(path, { method, credentials: "same-origin", headers: { "X-Marsad": "1" } });
  if (!r.ok) {
    const j = await r.json().catch(() => null);
    throw new ApiError(r.status, typeof j?.detail === "string" ? j.detail : "تعذّر التنزيل.");
  }
  const cd = r.headers.get("Content-Disposition") ?? "";
  const m = /filename\*=UTF-8''([^;]+)/.exec(cd);
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await r.clone().blob());
  a.download = m ? decodeURIComponent(m[1]) : fallback;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  return r;
}

// ---------- أثر هذا الحكم (على بطاقة الشائعة) ----------

type Impact = { views: number; shares: Record<string, number>; via: Record<string, number>; where: Record<string, number>; helpful_yes: number;
  helpful_no: number; helpful_ratio: number | null; tips: number; returns: number; note: string };
type ClaimReach = { impact: Impact; alt: string; codes: { code: string; size: string }[]; og_card: boolean; page: { path: string } | null;
  settings: { tts: boolean; feedback: boolean }; privacy_needed?: boolean; cues: Cues };

const list = (o: Record<string, number>) => Object.entries(o).map(([k, n]) => `${k} ${n}`).join("، ");

export function ImpactPanel({ cid }: { cid: number }) {
  const can = useCan();
  const l = useLoad(() => api<ClaimReach>(`/api/reach/claims/${cid}`), [cid], { keep: true });
  const [m, setM] = useState<M>(null);
  const [busy, submit] = useSubmit();
  const d = l.data;
  const [og, setOg] = useState<"" | "busy" | "done" | "fail">("");
  useEffect(() => {  // صورة معاينة الرابط 1200×630: تُرسم هنا وتُحفظ للصفحة العامة حين تُنشر أو يُصحَّح حكمها
    if (!d?.page || d.og_card || d.privacy_needed || !can("verdicts.approve") || og) return;
    setOg("busy");
    (async () => {
      const c = await api<CardData>(`/api/claims/${cid}/card`);
      await document.fonts.ready;
      const cv = document.createElement("canvas");
      draw(cv, c, "", false, document.querySelector(".app") ?? undefined, { size: "wide" });
      const blob = await new Promise<Blob | null>((res) => cv.toBlob(res, "image/png"));
      if (!blob) throw new Error("png");
      const fd = new FormData(); fd.append("file", blob, "og.png");
      await apiForm(`/api/reach/claims/${cid}/og-card`, fd);
    })().then(() => { setOg("done"); l.reload(); }, () => setOg("fail"));
  }, [d, cid]);  // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return null;
  const i = d.impact;
  const voice = () => submit(async () => {
    setM(null);
    try { await download(`/api/reach/claims/${cid}/voice`, `رد صوتي - شائعة ${cid}.ogg`); setM({ k: "ok", t: "نُزّل الرد الصوتي. اسمعه كاملًا قبل إرساله بنفسك." }); }
    catch (x) { setM(err(x)); }
  });
  return (
    <section className="card" aria-label="أثر هذا الحكم" data-impact>
      <h2>أثر هذا الحكم</h2>
      {!d.page ? <span className="mu">تظهر الأعداد بعد «انشر صفحة الحكم» في «صفحة كيف تحققنا العامة» أدناه.</span> : <>
        <div className="row"><span className="f">زيارات صفحة «كيف تحققنا»</span><b data-views>{countAr(i.views, { ...VIEW, zero: "لا زيارات بعد" })}</b></div>
        <div className="row"><span className="f">مشاركات من الصفحة</span><b>{Object.keys(i.shares).length ? list(i.shares) : countAr(0, { ...SHARE, zero: "لا مشاركات بعد" })}</b></div>
        {Object.keys(i.via).length > 0 && <div className="row"><span className="f">من أين جاء القرّاء</span><b>{list(i.via)}</b></div>}
        <div className="row"><span className="f">«هل ساعدك هذا؟»</span><b>{i.helpful_yes + i.helpful_no ? `نعم ${i.helpful_yes} · لا ${i.helpful_no}` : "لا إجابات بعد"}</b></div>
        {Object.keys(i.where).length > 0 && <div className="row"><span className="f">أين وصلتهم الشائعة</span><b>{list(i.where)}</b></div>}
      </>}
      {d.page && <span className="mu" style={{ fontSize: 12 }} data-og-card>{d.og_card ? "صورة معاينة الرابط جاهزة: تظهر حين يُرسل رابط الصفحة في واتساب أو إكس أو فيسبوك." : og === "busy" ? "تُجهَّز صورة معاينة الرابط…" : og === "fail" ? "تعذّر تجهيز صورة معاينة الرابط." : "تُجهَّز صورة معاينة الرابط حين يفتح المحرّر هذه الصفحة."}</span>}
      <div className="row"><span className="f">بلاغات مطابقة لهذه الشائعة</span><b>{countAr(i.tips, { ...TIP, zero: "لا بلاغات" })}</b></div>
      <span className="mu" style={{ fontSize: 12 }}>{i.note}</span>
      {d.codes.length > 0 && <span className="mu" style={{ fontSize: 12 }} data-codes>رموز التحقق على البطاقات المنزّلة: {d.codes.map((c) => c.code).join("، ")}. يفحصها أي قارئ في صفحة «تحقق من بطاقة».</span>}
      {d.settings.tts && (can("claims.create") || can("verdicts.approve")) && <>
        <button className="btn sm" disabled={busy || !!d.privacy_needed} onClick={voice} data-voice>رد صوتي (تجريبي)</button>
        <span className="mu" style={{ fontSize: 12 }}>يقرأ الرد الجاهز بالحقيقة أولًا بصوت عربي على الجهاز، فتسمعه ثم ترسله بنفسك. النطق قد يخطئ في بعض الكلمات.</span>
      </>}
      <Msg m={m} />
    </section>
  );
}

// ---------- إشارات التلاعب في النص ----------

type Cues = { spans: { start: number; end: number; text: string; kind: string; label: string }[]; kinds: Record<string, number>; note: string };

export function CuesView({ text, cues }: { text: string; cues: Cues }) {
  if (!cues.spans.length) return null;
  const parts: React.ReactNode[] = [];
  let at = 0;
  cues.spans.forEach((s, i) => {
    if (s.start > at) parts.push(text.slice(at, s.start));
    parts.push(<mark key={i} title={s.label} data-cue={s.kind}>{text.slice(s.start, s.end)}</mark>);
    at = s.end;
  });
  parts.push(text.slice(at));
  return (
    <details className="card" data-cues>
      <summary><b>إشارات تلاعب في النص</b> <span className="mu">{Object.entries(cues.kinds).map(([k, n]) => `${k} (${n})`).join("، ")}</span></summary>
      <p style={{ lineHeight: 2 }}>{parts}</p>
      <span className="mu" style={{ fontSize: 12 }}>{cues.note}</span>
    </details>
  );
}

export function CuesPanel({ cid, text }: { cid: number; text: string }) {
  const [c, setC] = useState<Cues | null>(null);
  useEffect(() => { api<Cues>("/api/reach/cues", { method: "POST", body: { text } }).then(setC).catch(() => setC(null)); }, [cid, text]);
  return c ? <CuesView text={text} cues={c} /> : null;
}

// ---------- الإدارة ← الوصول والتفاعل ----------

type ReachSettings = { feedback: boolean; share_links: boolean; about_page: boolean; public_search: boolean; index: boolean; links_mode: string; license: string;
  tts: boolean; ai_detectors: boolean; landmarks: boolean; base_url: string; base_local: boolean; has_logo: boolean;
  static: { exported: boolean; at?: string; stale: boolean; uploaded: boolean; message: string; file?: string };
  tts_status: { available: boolean; reason: string }; ai_status: { available: boolean; reason: string } };

const SWITCHES: { k: keyof ReachSettings; ar: string; hint: string }[] = [
  { k: "share_links", ar: "«أرسلها لمن أرسل لك الشائعة» على صفحات الأحكام والحدث الجاري", hint: "روابط واتساب وتيليغرام وإكس وفيسبوك ونسخ الرابط، دون JavaScript. يُعدّ الضغط رقمًا فقط." },
  { k: "feedback", ar: "«هل ساعدك هذا؟» و«أين وصلتك الشائعة؟» على صفحات الأحكام", hint: "أعداد مجمّعة في اليوم فقط: لا عنوان ولا ملف تعريف ولا بصمة جهاز." },
  { k: "about_page", ar: "صفحة «من نحن ومنهجيتنا» العامة", hint: "من حقول «الشفافية»، مع تعريف كل حكم ودرجات الأدلة وأعداد الوصول الشهرية. تحتاجها طلبات IFCN وEFCSN." },
  { k: "public_search", ar: "«ابحث في أحكامنا» للجمهور، و«قد تكون هذه هي» في نموذج البلاغات", hint: "يعرض أحكامًا منشورة فقط لها صفحة «كيف تحققنا» ومرّت بفحص الخصوصية. لا يولّد أي نص." },
  { k: "index", ar: "اسمح لمحركات البحث بفهرسة صفحات الأحكام (مع ClaimReview في الصفحة)", hint: "متوقف افتراضيًا: الصفحات لا تظهر في محركات البحث." },
  { k: "tts", ar: "الرد الصوتي (تجريبي)", hint: "صوت عربي محلي مجاني (Piper). يُسمع قبل الإرسال اليدوي." },
  { k: "ai_detectors", ar: "الكاشف المحلي للصور المولّدة (اختياري)", hint: "نموذج مفتوح على الجهاز. النتيجة «مؤشر» دائمًا، ويخطئ كثيرًا مع الصور المعاد ضغطها." },
  { k: "landmarks", ar: "البحث بالمعالم في مستخرج OpenStreetMap", hint: "يحتاج استيراد مستخرج صغير (الأردن والجوار) أدناه." },
];

export function ReachAdmin() {
  const l = useLoad(() => api<ReachSettings>("/api/reach/settings"), []);
  const [s, setS] = useState<ReachSettings | null>(null);
  const [m, setM] = useState<M>(null);
  const [lic, setLic] = useState("");
  const [busy, submit] = useSubmit();
  const logo = useRef<HTMLInputElement>(null);
  const osm = useRef<HTMLInputElement>(null);
  useEffect(() => { if (l.data) { setS(l.data); setLic(l.data.license); } }, [l.data]);
  const save = (body: Partial<ReachSettings>) => {
    const before = s;
    setS((cur) => (cur ? { ...cur, ...body } : cur));  // يظهر الاختيار فورًا، ويُعاد إن رفضه الخادم
    setM(null);
    api<ReachSettings>("/api/reach/settings", { method: "PUT", body }).then((r) => { setS(r); setM({ k: "ok", t: "حُفظ." }); },
      (x) => { setS(before); setM(err(x)); });
  };
  const file = (path: string, input: HTMLInputElement | null, ok: string, method = "PUT") => submit(async () => {
    const f = input?.files?.[0];
    if (!f) return;
    setM(null);
    try {
      const fd = new FormData(); fd.append("file", f);
      const r = method === "PUT" ? await fetch(path, { method, credentials: "same-origin", headers: { "X-Marsad": "1" }, body: fd }).then(async (x) => {
        if (!x.ok) throw new ApiError(x.status, (await x.json().catch(() => null))?.detail ?? "تعذّر الرفع."); return x.json(); }) : await apiForm(path, fd);
      setM({ k: "ok", t: ok.replace("{n}", String((r as { imported?: number }).imported ?? "")) }); l.reload();
    } catch (x) { setM(err(x)); } finally { if (input) input.value = ""; }
  });
  if (!s) return <LoadState l={l} what="إعدادات الوصول" />;
  return (
    <section className="card" data-reach-admin aria-label="الوصول والتفاعل">
      <h2>الوصول والتفاعل</h2>
      <span className="mu" style={{ fontSize: 13 }}>ما يُضاف إلى الصفحات العامة، وأدوات اختيارية تعمل على الجهاز. لا شيء يُنشر أو يُرسل دون ضغطة إنسان.</span>
      {SWITCHES.map((x) => (
        <label key={x.k} className="row" style={{ gap: 6, alignItems: "flex-start" }}>
          <input type="checkbox" checked={!!s[x.k]} onChange={(e) => save({ [x.k]: e.target.checked })} />
          <span>{x.ar}<br /><span className="mu" style={{ fontSize: 12 }}>{x.hint}</span></span>
        </label>
      ))}
      {s.tts && !s.tts_status.available && <div className="msg warn">{s.tts_status.reason}</div>}
      {s.ai_detectors && !s.ai_status.available && <div className="msg warn">{s.ai_status.reason}</div>}
      <label className="fld">الروابط في الردود الجاهزة والبطاقة
        <select className="inp" value={s.links_mode} onChange={(e) => save({ links_mode: e.target.value })}>
          <option value="article">رابط المقال إن وُجد، وإلا رابط صفحة «كيف تحققنا»</option>
          <option value="both">الرابطان معًا</option>
        </select></label>
      {(!s.base_url || s.base_local) && <span className="mu" style={{ fontSize: 12 }}>رابط صفحة الحكم لا يُضاف إلى الردود قبل كتابة «عنوان الصفحات العامة» بعنوان يفتحه الجمهور.</span>}
      <h3>شعار الجهة على البطاقات</h3>
      <span className="mu" style={{ fontSize: 12 }}>شعار جهتكم أنتم فقط (PNG أو JPG حتى 512 كيلوبايت)، يُرسم في زاوية ثابتة. لا شعارات جامعات أو معاهد أو جهات أخرى.</span>
      <div className="row" style={{ gap: 8 }}>
        <input ref={logo} type="file" accept="image/png,image/jpeg" aria-label="ملف الشعار" />
        <button className="btn sm" disabled={busy} onClick={() => file("/api/reach/logo", logo.current, "حُفظ الشعار.")}>ارفع الشعار</button>
        {s.has_logo && <button className="btn sm" disabled={busy} onClick={() => submit(async () => { await api("/api/reach/logo", { method: "DELETE" }); l.reload(); })}>أزل الشعار</button>}
      </div>
      <h3>صدّر الصفحات العامة</h3>
      <span className="mu" style={{ fontSize: 12 }}>ملف ZIP بصفحات الأحكام والحدث الجاري والتنبيهات وسجل التصحيحات و«من نحن» بروابط نسبية، لترفعه إلى موقعكم أو استضافة مجانية. يناسب نسخة الجهاز التي لا يفتحها الجمهور.</span>
      {s.static.message && <div className="msg warn" data-static-stale>{s.static.message}</div>}
      {s.static.exported && s.static.at && <span className="mu" style={{ fontSize: 12 }}>آخر تصدير: {fmtDateTimeAr(s.static.at)}{s.static.uploaded ? " · رُفع" : ""}</span>}
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <button className="btn sm pri" disabled={busy} data-static-export onClick={() => submit(async () => {
          setM(null);
          try { await download("/api/reach/static-export", "الصفحات العامة.zip"); setM({ k: "ok", t: "نُزّل الملف وحُفظت نسخة في «ملفات النقل ← الصفحات العامة». ارفعه ثم اضغط «رفعتها»." }); l.reload(); }
          catch (x) { setM(err(x)); }
        })}>صدّر الصفحات العامة</button>
        {s.static.exported && !s.static.uploaded && <button className="btn sm" disabled={busy} onClick={() => submit(async () => { await api("/api/reach/static-export/uploaded", { method: "POST" }); l.reload(); })}>رفعتها</button>}
      </div>
      <h3>حزمة إعادة النشر للشركاء</h3>
      <span className="mu" style={{ fontSize: 12 }}>أحكام الأسبوع العامة (النص بعد فحص الخصوصية، والنص البديل، وصورة المعاينة) مع سطر الرخصة، لإذاعات ومواقع محلية. للتنزيل فقط: ترسلها أنت.</span>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <label className="fld" style={{ flex: "1 1 200px" }}>سطر الرخصة<input className="inp" value={lic} onChange={(e) => setLic(e.target.value)} onBlur={() => lic !== s.license && save({ license: lic })} /></label>
        <button className="btn sm" disabled={busy} data-republish onClick={() => submit(async () => {
          setM(null);
          try { const r = await download("/api/reach/republish-kit?days=7", "حزمة إعادة النشر.zip"); setM({ k: "ok", t: `نُزّلت الحزمة (${r.headers.get("X-Marsad-Count") ?? 0} من الأحكام).` }); }
          catch (x) { setM(err(x)); }
        })}>نزّل حزمة الأسبوع</button>
      </div>
      <h3>مستخرج OpenStreetMap للبحث بالمعالم</h3>
      <span className="mu" style={{ fontSize: 12 }}>نزّل مستخرج الأردن (ملف .osm غير مضغوط، أو GeoJSON) من موقع مجاني مثل Geofabrik، ثم ارفعه هنا. تُحفظ المعالم المفيدة فقط (مساجد، أبراج، محطات وقود، مستشفيات…).</span>
      <div className="row" style={{ gap: 8 }}>
        <input ref={osm} type="file" accept=".osm,.xml,.geojson,.json" aria-label="ملف المستخرج" />
        <button className="btn sm" disabled={busy} onClick={() => file("/api/admin/landmarks/import", osm.current, "استُورد {n} معلمًا.", "POST")}>استورد</button>
      </div>
      <Msg m={m} />
    </section>
  );
}

// ---------- التنبيه المسبق ----------

type Tech = { key: string; name: string; explain: string; check: string };
type Pre = { id: number; title: string; technique: string; text: string; tip: string; status: string; path: string; created_at: string; approved_at: string | null; self_approved: boolean };
type Up = { id: number; name: string; starts: string; in_days: number; past: { id: number; text: string; label: string; year: number }[]; has_draft: boolean };

export function Prebunks() {
  const can = useCan();
  const l = useLoad(() => api<{ prebunks: Pre[]; techniques: Tech[]; upcoming: Up[] }>("/api/reach/prebunks"), []);
  const [f, setF] = useState({ title: "", technique: "", text: "", tip: "" });
  const [edit, setEdit] = useState<number | null>(null);
  const [m, setM] = useState<M>(null);
  const [busy, submit] = useSubmit();
  const d = l.data;
  const act = (fn: () => Promise<unknown>, ok: string) => submit(async () => { setM(null); try { await fn(); setM({ k: "ok", t: ok }); l.reload(); } catch (x) { setM(err(x)); } });
  const editor = can("verdicts.approve");
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }} data-prebunks>
      <section className="card">
        <h2>تنبيه مسبق: توقّعوا هذه الشائعة</h2>
        <span className="mu">قبل الامتحانات ورمضان والعواصف والانتخابات تعود الشائعات نفسها كل عام. التنبيه يقول الحقيقة أولًا ويسمّي الحيلة، دون أن يعيد الشائعة بتفاصيلها. يعتمده محرّر، ثم تكون له صفحة عامة ونص واتساب وبطاقة.</span>
        <LoadState l={l} what="التنبيهات" />
      </section>
      {d && d.upcoming.length > 0 && (
        <section className="card" aria-label="مواسم قادمة">
          <h2>مواسم قادمة: حصّن جمهورك</h2>
          {d.upcoming.map((u) => (
            <div key={u.id} className="row">
              <span className="f"><b>{u.name}</b> · {u.in_days ? `بعد ${countAr(u.in_days, { one: "يوم", two: "يومين", few: "أيام", many: "يومًا" })}` : "جارٍ الآن"}<br />
                <span className="mu" style={{ fontSize: 12 }}>{u.past.length ? `أحكام سابقة في الموسم: ${u.past.map((p) => `${p.label} (${p.year})`).join("، ")}` : "لا أحكام سابقة معتمدة في هذا الموسم بعد"}</span></span>
              <button className="btn sm" disabled={busy} data-from-season={u.id} onClick={() => act(() => api(`/api/reach/prebunks/from-season/${u.id}`, { method: "POST" }), "كُتبت مسودة من أحكام الموسم. راجعها ثم اطلب اعتمادها.")}>
                {u.has_draft ? "مسودة أخرى" : "حصّن جمهورك"}</button>
            </div>
          ))}
        </section>
      )}
      {d && (
        <section className="card" aria-label="تنبيه جديد">
          <h2>{edit ? "عدّل التنبيه" : "تنبيه جديد"}</h2>
          <label className="fld">العنوان<input className="inp" value={f.title} placeholder="مثلًا: قبل نتائج التوجيهي: روابط النتائج المزيفة" onChange={(e) => setF({ ...f, title: e.target.value })} /></label>
          <label className="fld">الحيلة
            <select className="inp" value={f.technique} onChange={(e) => setF({ ...f, technique: e.target.value })}>
              <option value="">— اختر —</option>{d.techniques.map((t) => <option key={t.key} value={t.key}>{t.name}</option>)}
            </select></label>
          {f.technique && <span className="mu" style={{ fontSize: 13 }}>{d.techniques.find((t) => t.key === f.technique)?.explain} <b>كيف تتحقق بنفسك في دقيقة:</b> {d.techniques.find((t) => t.key === f.technique)?.check}</span>}
          <label className="fld">النص (الحقيقة أولًا)<textarea className="inp" rows={4} value={f.text} onChange={(e) => setF({ ...f, text: e.target.value })} /></label>
          <label className="fld">نصيحتنا (اختياري)<input className="inp" value={f.tip} onChange={(e) => setF({ ...f, tip: e.target.value })} /></label>
          <div className="row" style={{ gap: 8 }}>
            <button className="btn sm pri" disabled={busy || f.title.trim().length < 4} onClick={() => act(async () => {
              await api(edit ? `/api/reach/prebunks/${edit}` : "/api/reach/prebunks", { method: edit ? "PUT" : "POST", body: f });
              setF({ title: "", technique: "", text: "", tip: "" }); setEdit(null);
            }, "حُفظت المسودة.")}>احفظ المسودة</button>
            {edit && <button className="btn sm" onClick={() => { setEdit(null); setF({ title: "", technique: "", text: "", tip: "" }); }}>إلغاء</button>}
          </div>
        </section>
      )}
      {d && (
        <section className="card" aria-label="التنبيهات">
          <h2>التنبيهات</h2>
          {!d.prebunks.length && <span className="mu">لا تنبيهات بعد.</span>}
          {d.prebunks.map((p) => <PrebunkRow key={p.id} p={p} techs={d.techniques} editor={editor} busy={busy}
            onEdit={() => { setEdit(p.id); setF({ title: p.title, technique: p.technique, text: p.text, tip: p.tip }); }}
            onAct={act} />)}
        </section>
      )}
      <Msg m={m} />
    </div>
  );
}

function PrebunkRow({ p, techs, editor, busy, onEdit, onAct }: { p: Pre; techs: Tech[]; editor: boolean; busy: boolean; onEdit: () => void;
  onAct: (fn: () => Promise<unknown>, ok: string) => void }) {
  const [copied, setCopied] = useState("");
  const wa = async () => {
    const o = await api<{ whatsapp: string }>(`/api/reach/prebunks/${p.id}/outputs`);
    try { await navigator.clipboard.writeText(o.whatsapp); setCopied("نُسخ نص واتساب."); } catch { setCopied(o.whatsapp); }
  };
  return (
    <div className="row" data-prebunk={p.status} style={{ alignItems: "flex-start" }}>
      <span className="f"><b>{p.title}</b> <span className={`pill ${p.status === "approved" ? "p-ok" : "p-n"}`}>{p.status === "approved" ? (p.self_approved ? "معتمد · اعتماد ذاتي" : "معتمد") : "مسودة"}</span><br />
        <span className="mu" style={{ fontSize: 12 }}>{techs.find((t) => t.key === p.technique)?.name ?? "دون حيلة محددة"} · {fmtDateAr(p.created_at)}</span>
        {p.path && <><br /><a href={p.path} target="_blank" rel="noreferrer noopener">الصفحة العامة</a></>}
        {copied && <><br /><span className="mu" style={{ fontSize: 12 }}>{copied}</span></>}</span>
      {p.status === "draft" && <button className="btn sm" onClick={onEdit}>عدّل</button>}
      {p.status === "draft" && editor && <button className="btn sm pri" disabled={busy} onClick={() => onAct(() => api(`/api/reach/prebunks/${p.id}/approve`, { method: "POST" }), "اعتُمد التنبيه ونُشرت صفحته.")}>اعتمد وانشر</button>}
      {p.status === "approved" && <button className="btn sm" onClick={wa}>انسخ نص واتساب</button>}
      {p.status === "approved" && editor && <button className="btn sm danger" disabled={busy} onClick={() => onAct(() => api(`/api/reach/prebunks/${p.id}/withdraw`, { method: "POST" }), "سُحب التنبيه.")}>اسحبه</button>}
    </div>
  );
}

// ---------- البث الصوتي ----------

type ASrc = { id: number; title: string; url: string; kind: string; kind_ar: string; windows: string; active: boolean; last_run: string | null; last_error: string; episodes: number };

export function AudioSources() {
  const can = useCan();
  const l = useLoad(() => api<{ sources: ASrc[]; transcription: { available: boolean; reason: string } }>("/api/reach/audio-sources"), []);
  const [f, setF] = useState({ title: "", url: "", kind: "podcast", windows: "" });
  const [m, setM] = useState<M>(null);
  const [busy, submit] = useSubmit();
  const nav = useNavigate();
  const manage = can("sources.manage") || can("verdicts.approve");
  const act = (fn: () => Promise<unknown>, ok: string) => submit(async () => { setM(null); try { await fn(); setM({ k: "ok", t: ok }); l.reload(); } catch (x) { setM(err(x)); } });
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }} data-audio-sources>
      <section className="card">
        <h2>البث الصوتي: إذاعة وبودكاست وبث مباشر</h2>
        <span className="mu">بودكاست (رابط RSS) تُفرَّغ حلقاته الجديدة، أو بث إذاعي/مباشر يُسجَّل في نوافذ تحددها (مثل البرامج الصباحية 07:00-10:00) قطعًا من 30 ثانية. التفريغ على الجهاز، والصوت يُحذف بعده. الجمل التي تستحق الفحص تظهر في «جلسة مباشرة»، وتحوّل أيًّا منها إلى شائعة بضغطة.</span>
        {l.data && !l.data.transcription.available && <div className="msg warn">{l.data.transcription.reason}</div>}
        <LoadState l={l} what="مصادر البث" />
      </section>
      {manage && (
        <section className="card" aria-label="أضف بثًا">
          <h2>أضف بثًا</h2>
          <div className="seg" role="group" aria-label="النوع">
            <button className={f.kind === "podcast" ? "on" : ""} aria-pressed={f.kind === "podcast"} onClick={() => setF({ ...f, kind: "podcast" })}>بودكاست</button>
            <button className={f.kind === "stream" ? "on" : ""} aria-pressed={f.kind === "stream"} onClick={() => setF({ ...f, kind: "stream" })}>بث مباشر</button>
          </div>
          <label className="fld">الاسم<input className="inp" value={f.title} placeholder="مثلًا: برنامج الصباح" onChange={(e) => setF({ ...f, title: e.target.value })} /></label>
          <label className="fld">{f.kind === "podcast" ? "رابط RSS للبودكاست" : "رابط البث (Icecast/MP3، أو YouTube مباشر إن وُجد yt-dlp)"}<input className="inp" dir="ltr" value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} /></label>
          {f.kind === "stream" && <label className="fld">نوافذ التسجيل بتوقيت غرفة الأخبار<input className="inp" dir="ltr" value={f.windows} placeholder="07:00-10:00, 18:00-19:00" onChange={(e) => setF({ ...f, windows: e.target.value })} /></label>}
          <button className="btn sm pri" style={{ alignSelf: "flex-start" }} disabled={busy || !f.url.trim()} onClick={() => act(async () => { await api("/api/reach/audio-sources", { method: "POST", body: f }); setF({ title: "", url: "", kind: f.kind, windows: "" }); }, "أُضيف البث.")}>أضف</button>
        </section>
      )}
      {l.data && (
        <section className="card" aria-label="مصادر البث">
          <h2>المصادر</h2>
          {!l.data.sources.length && <span className="mu">لا مصادر بث بعد.</span>}
          {l.data.sources.map((s) => (
            <div key={s.id} className="row" data-audio-source>
              <span className="f"><b>{s.title}</b> <span className="pill p-n">{s.kind_ar}</span>{!s.active && <span className="mu"> (متوقف)</span>}<br />
                <span className="mu" style={{ fontSize: 12 }} dir="auto">{s.url}{s.windows ? ` · ${s.windows}` : ""}{s.last_run ? ` · آخر تشغيل ${fmtDateTimeAr(s.last_run)}` : ""}</span>
                {s.last_error && <><br /><span className="msg err" style={{ fontSize: 12 }}>{s.last_error}</span></>}</span>
              {s.kind === "podcast" && <button className="btn sm" disabled={busy} onClick={() => act(async () => {
                const r = await api<{ episodes: { session_id: number }[] }>(`/api/reach/audio-sources/${s.id}/run`, { method: "POST" });
                if (r.episodes[0]) nav(`/live-session/${r.episodes[0].session_id}`);
              }, "لا حلقات جديدة.")}>فرّغ الحلقة الجديدة الآن</button>}
              {manage && <button className="btn sm" disabled={busy} onClick={() => act(() => api(`/api/reach/audio-sources/${s.id}`, { method: "PUT", body: { active: !s.active } }), s.active ? "أُوقف." : "شُغّل.")}>{s.active ? "أوقفه" : "شغّله"}</button>}
            </div>
          ))}
        </section>
      )}
      <Link to="/live-session">إلى «جلسة مباشرة»</Link>
      <Msg m={m} />
    </div>
  );
}

// ---------- أدوات الصور الإضافية ----------

type MediaRow = { id: number; filename: string; seen_at: string; kind: string };
type CompareOut = { findings: string[]; grade: string; files: { side: string; diff: string; flicker: string; orig: string; sus: string }; note: string };
const file = (sha: string) => `/api/labs/files/${sha}`;

function MediaPick({ label, value, onChange, rows }: { label: string; value: string; onChange: (v: string) => void; rows: MediaRow[] }) {
  return (
    <label className="fld" style={{ flex: "1 1 220px" }}>{label}
      <select className="inp" value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{rows.length ? "اختر صورة من المختبر…" : "لا صور في المختبر بعد"}</option>
        {rows.map((r) => <option key={r.id} value={r.id}>{r.filename || `صورة ${r.id}`} · {fmtDateTimeAr(r.seen_at)}</option>)}
      </select></label>
  );
}

export function ImageCompare() {
  const [q] = useSearchParams();
  const [rows, setRows] = useState<MediaRow[]>([]);
  const [a, setA] = useState(q.get("a") ?? "");
  const [b, setB] = useState(q.get("b") ?? "");
  const [r, setR] = useState<CompareOut | null>(null);
  const [view, setView] = useState<"side" | "slider" | "diff" | "flicker">("side");
  const [pos, setPos] = useState(50);
  const [m, setM] = useState<M>(null);
  const [busy, submit] = useSubmit();
  useEffect(() => { api<MediaRow[]>("/api/labs/media?kind=image").then(setRows).catch(() => setRows([])); }, []);
  const go = () => submit(async () => {
    setM(null); setR(null);
    const fd = new FormData(); fd.append("a", a); fd.append("b", b);
    try { setR(await apiForm<CompareOut>("/api/labs/compare", fd)); } catch (x) { setM(err(x)); }
  });
  return (
    <section className="card" data-compare aria-label="قارن صورتين">
      <h2>قارن صورتين</h2>
      <span className="mu">الأصل (الأقدم، من البحث العكسي مثلًا) والصورة المشتبه بها. تُحاذى تلقائيًا بالمقاس والقص والانعكاس، ثم تُعرض الفروق. ما لم يتطابق الملفان تمامًا فأعلى درجة «مؤشر قوي».</span>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <MediaPick label="الأصل" value={a} onChange={setA} rows={rows} />
        <MediaPick label="المشتبه بها" value={b} onChange={setB} rows={rows} />
      </div>
      <Link className="mu" to="/media-lab">ارفع الصورتين أولًا في «الصور والفيديو»</Link>
      <button className="btn sm pri" style={{ alignSelf: "flex-start" }} disabled={busy || !a || !b || a === b} onClick={go}>{busy ? "يقارن…" : "قارن"}</button>
      {r && <>
        <div className="row"><span className="f"><ul style={{ margin: 0 }}>{r.findings.map((x) => <li key={x}>{x}</li>)}</ul></span><span className="pill p-warn">{r.grade}</span></div>
        <div className="seg" role="group" aria-label="طريقة العرض">
          {([["side", "جنبًا إلى جنب"], ["slider", "شريط منزلق"], ["diff", "خريطة الفروق"], ["flicker", "متناوبة"]] as const).map(([k, ar]) =>
            <button key={k} className={view === k ? "on" : ""} aria-pressed={view === k} onClick={() => setView(k)}>{ar}</button>)}
        </div>
        {view === "side" && <Loupe src={file(r.files.side)} alt="المشتبه بها يسارًا والأصل يمينًا" />}
        {view === "diff" && <Loupe src={file(r.files.diff)} alt="خريطة الفروق: الأحمر حيث تختلف الصورتان" />}
        {view === "flicker" && <img src={file(r.files.flicker)} alt="الصورتان تتناوبان" style={{ maxWidth: "100%" }} />}
        {view === "slider" && <div data-slider>
          <div style={{ position: "relative", maxWidth: 900 }}>
            <img src={file(r.files.orig)} alt="الأصل" style={{ display: "block", width: "100%" }} />
            <img src={file(r.files.sus)} alt="المشتبه بها" style={{ position: "absolute", inset: 0, width: "100%", display: "block", clipPath: `inset(0 ${100 - pos}% 0 0)` }} />
          </div>
          <input type="range" min={0} max={100} value={pos} aria-label="موضع الشريط: يسارًا المشتبه بها، ويمينًا الأصل" onChange={(e) => setPos(Number(e.target.value))} style={{ width: "100%", maxWidth: 900 }} />
        </div>}
        <span className="mu" style={{ fontSize: 12 }}>{r.note} حُفظت النتيجة فحصًا على الصورة المشتبه بها مع بصمتي الصورتين.</span>
      </>}
      <Msg m={m} />
    </section>
  );
}

/** مكبّر يتبع المؤشر (حتى ×8) على أي صورة في المختبر. */
export function Loupe({ src, alt, maxHeight = 520 }: { src: string; alt: string; maxHeight?: number }) {
  const [z, setZ] = useState(0);
  const [p, setP] = useState<{ x: number; y: number; w: number; h: number } | null>(null);
  return (
    <div data-loupe>
      <div className="row" style={{ gap: 6 }}>
        <span className="mu" style={{ fontSize: 12 }}>المكبّر:</span>
        <div className="seg" role="group" aria-label="التكبير">
          {[0, 2, 4, 8].map((k) => <button key={k} className={z === k ? "on" : ""} aria-pressed={z === k} onClick={() => setZ(k)}>{k ? `×${k}` : "بلا"}</button>)}
        </div>
      </div>
      <div style={{ position: "relative", display: "inline-block", maxWidth: "100%" }}
        onMouseMove={(e) => { const r = (e.currentTarget as HTMLDivElement).getBoundingClientRect(); setP({ x: e.clientX - r.left, y: e.clientY - r.top, w: r.width, h: r.height }); }}
        onMouseLeave={() => setP(null)}>
        <img src={src} alt={alt} style={{ maxWidth: "100%", maxHeight, display: "block", borderRadius: 8 }} />
        {z > 0 && p && <div aria-hidden="true" style={{ position: "absolute", left: p.x - 80, top: p.y - 80, width: 160, height: 160, borderRadius: "50%", border: "2px solid var(--ac, #0f766e)",
          pointerEvents: "none", backgroundImage: `url(${src})`, backgroundRepeat: "no-repeat", backgroundSize: `${p.w * z}px ${p.h * z}px`,
          backgroundPosition: `${-(p.x * z - 80)}px ${-(p.y * z - 80)}px`, boxShadow: "0 2px 10px rgba(0,0,0,.35)" }} />}
      </div>
    </div>
  );
}

type Check = { check: string; grade: string; summary: string; result: Record<string, unknown> };
type MediaLite = { id: number; kind: string; sha256: string; origin: string; checks: Check[] };

/** في مختبر الصور: المكبّر، وفحوص إضافية (جداول الضغط و«الشبح» والضجيج)، وقارن بصورة أخرى، والكاشف المحلي. */
export function ImageExtras({ m, onChange }: { m: MediaLite; onChange: () => void }) {
  const [msg, setMsg] = useState<M>(null);
  const [busy, submit] = useSubmit();
  const [show, setShow] = useState<"" | "ghost" | "noise">("");
  const ck = (k: string) => m.checks.find((c) => c.check === k);
  const quant = ck("quant"), ghost = ck("ghost"), noise = ck("noise"), comp = ck("compare"), ai = ck("ai_local");
  const run = (path: string) => submit(async () => { setMsg(null); try { await api(path, { method: "POST" }); onChange(); } catch (x) { setMsg(err(x)); } });
  if (m.kind !== "image") return null;
  return (
    <section className="card" data-image-extras aria-label="فحوص إضافية">
      <h2>فحوص إضافية ومكبّر</h2>
      <Loupe src={file(m.sha256)} alt="الصورة مع المكبّر" maxHeight={360} />
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <button className="btn sm" disabled={busy} data-forensics onClick={() => run(`/api/labs/media/${m.id}/forensics`)}>{quant || ghost ? "أعد الفحوص الإضافية" : "افحص جداول الضغط و«الشبح» والضجيج"}</button>
        <Link className="btn sm" to={`/lab-tools?b=${m.id}`}>قارن بصورة أصلية</Link>
        <button className="btn sm" disabled={busy} onClick={() => run(`/api/labs/media/${m.id}/ai-local`)}>الكاشف المحلي للصور المولّدة</button>
      </div>
      {quant && <div className="row"><span className="f">{quant.summary}</span><span className="pill p-n">{quant.grade}</span></div>}
      {ghost && <div className="row"><span className="f">{ghost.summary}</span><button className="btn sm" onClick={() => setShow(show === "ghost" ? "" : "ghost")}>{show === "ghost" ? "أخفِ" : "اعرض"}</button></div>}
      {show === "ghost" && ghost && <Loupe src={file(String(ghost.result.heatmap_sha))} alt="خرائط الشبح" />}
      {noise && <div className="row"><span className="f">{noise.summary}</span><button className="btn sm" onClick={() => setShow(show === "noise" ? "" : "noise")}>{show === "noise" ? "أخفِ" : "اعرض"}</button></div>}
      {show === "noise" && noise && <Loupe src={file(String(noise.result.heatmap_sha))} alt="خريطة بقايا الضجيج" />}
      {comp && <div className="row"><span className="f">{comp.summary}</span><span className="pill p-warn">{comp.grade}</span></div>}
      {ai && <div className="row"><span className="f">{ai.summary}</span><span className="pill p-n">{ai.grade}</span></div>}
      <span className="mu" style={{ fontSize: 12 }}>كل هذه مؤشرات بصرية لا تثبت تعديلًا وحدها. الحكم لك بعد فحوص أخرى.</span>
      <Msg m={msg} />
    </section>
  );
}

/** صورة من بلاغ عام: «الموقع قد يكون موقع المبلّغ»، ويُخفى خلف ضغطة تُسجَّل. */
export function TipLocationGate({ mid, children }: { mid: number; children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  if (open) return <>{children}</>;
  return (
    <div className="msg warn" data-tip-location>من بلاغ عام: الموقع قد يكون موقع المبلّغ نفسه (بيته أو عمله).{" "}
      <button className="btn sm" onClick={() => api(`/api/labs/media/${mid}/location-view`, { method: "POST" }).then(() => setOpen(true)).catch(() => setOpen(true))}>اعرض الموقع (يُسجَّل)</button>
    </div>
  );
}

type Ring = { rings: { elevation: number; count: number }[]; points: [number, number][]; cities: { name: string; km: number }[]; note: string; grade: string };

export function ShadowTool() {
  const blank = { when: "", tz: "Asia/Amman", height: "", shadow: "", azimuth: "" };
  const [ps, setPs] = useState([{ ...blank }]);
  const [r, setR] = useState<Ring | null>(null);
  const [m, setM] = useState<M>(null);
  const [busy, submit] = useSubmit();
  const up = (i: number, k: string, v: string) => setPs(ps.map((p, j) => (j === i ? { ...p, [k]: v } : p)));
  const go = () => submit(async () => {
    setM(null); setR(null);
    try {
      setR(await api<Ring>("/api/labs/shadow", { method: "POST", body: { photos: ps.map((p) => ({ when: p.when, tz: p.tz, height: Number(p.height), shadow: Number(p.shadow), azimuth: p.azimuth ? Number(p.azimuth) : null })) } }));
    } catch (x) { setM(err(x)); }
  });
  return (
    <section className="card" data-shadow aria-label="أين قد تكون الصورة">
      <h2>أين قد تكون الصورة؟ (من الظل)</h2>
      <span className="mu">إن عرفت ساعة الالتقاط وطول جسم عمودي في الصورة وطول ظله (بالوحدة نفسها، ولو تقديرًا)، تُحسب حلقة الأماكن التي تكون فيها الشمس بهذا الارتفاع في تلك اللحظة. صورة ثانية في وقت آخر تضيّق الحلقة.</span>
      {ps.map((p, i) => (
        <div key={i} className="row" style={{ gap: 6, flexWrap: "wrap" }}>
          <div style={{ flex: "2 1 300px" }}><DateTimeField label="تاريخ ووقت الالتقاط" value={p.when} onChange={(v) => up(i, "when", v)} /></div>
          <label className="fld" style={{ flex: "1 1 150px" }}>المنطقة الزمنية<input className="inp" dir="ltr" value={p.tz} onChange={(e) => up(i, "tz", e.target.value)} /></label>
          <label className="fld" style={{ flex: "1 1 100px" }}>طول الجسم<input className="inp" inputMode="decimal" value={p.height} onChange={(e) => up(i, "height", e.target.value)} /></label>
          <label className="fld" style={{ flex: "1 1 100px" }}>طول الظل<input className="inp" inputMode="decimal" value={p.shadow} onChange={(e) => up(i, "shadow", e.target.value)} /></label>
          <label className="fld" style={{ flex: "1 1 130px" }}>اتجاه الشمس (اختياري، درجات)<input className="inp" inputMode="decimal" value={p.azimuth} onChange={(e) => up(i, "azimuth", e.target.value)} /></label>
        </div>
      ))}
      <div className="row" style={{ gap: 8 }}>
        {ps.length < 2 && <button className="btn sm" onClick={() => setPs([...ps, { ...blank }])}>أضف صورة ثانية</button>}
        <button className="btn sm pri" disabled={busy || ps.some((p) => !p.when || !p.height || !p.shadow)} onClick={go}>احسب</button>
      </div>
      {r && <>
        <span>ارتفاع الشمس: {r.rings.map((x) => `${x.elevation}°`).join(" و")} · {r.points.length ? `نقاط محتملة: ${r.points.length}` : "لا تقاطع بين الحلقتين"}</span>
        {r.cities.length > 0 ? <ul>{r.cities.map((c) => <li key={c.name}>{c.name} (نحو {c.km} كم من الحلقة)</li>)}</ul> : <span className="mu">لا مدينة من القائمة قريبة من الحلقة.</span>}
        <span className="mu" style={{ fontSize: 12 }}>{r.note}</span>
      </>}
      <Msg m={m} />
    </section>
  );
}

type Yt = { video_id: string; watch: string; thumbnails: { label: string; url: string; search: { name: string; url: string }[] }[]; note: string;
  facts?: { upload_date: string; title: string; channel: string }; facts_error?: string };

export function YoutubeTool() {
  const [url, setUrl] = useState("");
  const [r, setR] = useState<Yt | null>(null);
  const [m, setM] = useState<M>(null);
  const [busy, submit] = useSubmit();
  const go = (page: boolean) => submit(async () => {
    setM(null);
    try { setR(await api<Yt>("/api/labs/youtube", { method: "POST", body: { url, page } })); } catch (x) { setM(err(x)); }
  });
  return (
    <section className="card" data-youtube aria-label="صور YouTube المصغّرة">
      <h2>فيديو YouTube: الصور المصغّرة وتاريخ الرفع</h2>
      <span className="mu">الصور المصغّرة تُبحث عكسيًا لمعرفة أين ظهر الفيديو أولًا. لا يُرسل شيء إلى محرك بحث إلا حين تضغط رابطه.</span>
      <input className="inp" dir="ltr" placeholder="https://www.youtube.com/watch?v=…" value={url} onChange={(e) => setUrl(e.target.value)} aria-label="رابط الفيديو" />
      <div className="row" style={{ gap: 8 }}>
        <button className="btn sm pri" disabled={busy || !url.trim()} onClick={() => go(false)}>اعرض الصور المصغّرة</button>
        <button className="btn sm" disabled={busy || !url.trim()} onClick={() => go(true)}>واقرأ تاريخ الرفع من صفحة الفيديو</button>
      </div>
      {r && <>
        {r.facts && <div className="row"><span className="f">{r.facts.title}{r.facts.channel ? ` · ${r.facts.channel}` : ""}</span><b>{r.facts.upload_date ? `رُفع ${fmtDateAr(r.facts.upload_date)}` : "تاريخ الرفع غير ظاهر"}</b></div>}
        {r.facts_error && <div className="msg warn">{r.facts_error}</div>}
        <div style={{ display: "flex", flexWrap: "wrap", gap: 10 }}>
          {r.thumbnails.map((t) => (
            <figure key={t.url} style={{ margin: 0, width: 200 }}>
              <img src={t.url} alt={t.label} width={200} height={112} loading="lazy" referrerPolicy="no-referrer" style={{ objectFit: "cover", borderRadius: 6 }} onError={(e) => { (e.target as HTMLImageElement).style.opacity = "0.2"; }} />
              <figcaption className="mu" style={{ fontSize: 12 }}>{t.label}: {t.search.map((s, i) => <span key={s.url}>{i ? " · " : ""}<a href={s.url} target="_blank" rel="noreferrer noopener">{s.name}</a></span>)}</figcaption>
            </figure>
          ))}
        </div>
        <span className="mu" style={{ fontSize: 12 }}>{r.note}</span>
      </>}
      <Msg m={m} />
    </section>
  );
}

type Land = { enabled: boolean; total: number; kinds: Record<string, number>; names: Record<string, string> };
type LandRes = { results: { lat: number; lon: number; anchor: { kind: string; name: string }; near: { kind: string; name: string; m: number }[]; osm: string }[]; message: string; note: string };

export function LandmarkTool() {
  const l = useLoad(() => api<Land>("/api/labs/landmarks"), []);
  const [q, setQ] = useState("");
  const [rad, setRad] = useState(200);
  const [r, setR] = useState<LandRes | null>(null);
  const [m, setM] = useState<M>(null);
  const [busy, submit] = useSubmit();
  const d = l.data;
  return (
    <section className="card" data-landmarks aria-label="البحث بالمعالم">
      <h2>ابحث عن المكان بمعالمه</h2>
      <span className="mu">اكتب ما تراه في الصورة، مثل «مسجد وبرج اتصالات ومحطة وقود»، فتظهر الأماكن التي تجتمع فيها ضمن المسافة. من مستخرج OpenStreetMap على الجهاز، دون إنترنت.</span>
      <LoadState l={l} what="المعالم" />
      {d && !d.enabled && <div className="msg warn">البحث بالمعالم متوقف. يفعّله المدير ويستورد المستخرج من «الإدارة ← الصفحات العامة ← الوصول والتفاعل».</div>}
      {d?.enabled && <>
        <span className="mu" style={{ fontSize: 12 }}>المعالم المعروفة: {Object.entries(d.names).map(([k, n]) => `${n}${d.kinds[k] ? ` (${d.kinds[k]})` : ""}`).join("، ")}</span>
        <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
          <input className="inp" style={{ flex: "3 1 260px" }} value={q} onChange={(e) => setQ(e.target.value)} placeholder="مسجد وبرج اتصالات ومحطة وقود" aria-label="المعالم" />
          <label className="fld" style={{ flex: "1 1 120px" }}>ضمن (متر)<input className="inp" type="number" min={20} max={2000} value={rad} onChange={(e) => setRad(Number(e.target.value))} /></label>
          <button className="btn sm pri" disabled={busy || !q.trim()} onClick={() => submit(async () => { setM(null); try { setR(await api<LandRes>("/api/labs/landmarks/search", { method: "POST", body: { q, radius: rad } })); } catch (x) { setM(err(x)); } })}>ابحث</button>
        </div>
      </>}
      {r && <>
        {r.message && <span className="mu">{r.message}</span>}
        {r.results.map((x) => (
          <div key={`${x.lat},${x.lon}`} className="row">
            <span className="f">{x.anchor.kind}{x.anchor.name ? ` «${x.anchor.name}»` : ""} · {x.near.map((n) => `${n.kind} على ${n.m} م`).join("، ")}<br /><span className="mu" dir="ltr" style={{ fontSize: 12 }}>{x.lat}, {x.lon}</span></span>
            <a className="btn sm" href={x.osm} target="_blank" rel="noreferrer noopener">افتح في الخريطة</a>
          </div>
        ))}
        {r.note && <span className="mu" style={{ fontSize: 12 }}>{r.note}</span>}
      </>}
      <Msg m={m} />
    </section>
  );
}

/** «أدوات الصور الإضافية»: قارن صورتين، الظل، YouTube، المعالم. */
export function LabTools() {
  const { tool } = useParams();
  const [q] = useSearchParams();
  const tabs = [["compare", "قارن صورتين"], ["shadow", "الموقع من الظل"], ["youtube", "صور YouTube"], ["landmarks", "المعالم"]] as const;
  const cur = tool ?? (q.get("b") ? "compare" : "compare");
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }} data-lab-tools>
      <nav className="seg" aria-label="أدوات الصور">{tabs.map(([k, ar]) => <Link key={k} className={cur === k ? "on" : ""} aria-current={cur === k ? "page" : undefined} to={`/lab-tools/${k}${k === "compare" && q.get("b") ? `?b=${q.get("b")}` : ""}`}>{ar}</Link>)}</nav>
      {cur === "compare" && <ImageCompare />}
      {cur === "shadow" && <ShadowTool />}
      {cur === "youtube" && <YoutubeTool />}
      {cur === "landmarks" && <LandmarkTool />}
    </div>
  );
}

// ---------- تقييم المواقع: مواقع يديرها الطرف نفسه؟ ----------

type Grp = { kind: string; kind_ar: string; value: string; outlets: { id: number; name: string }[]; strength: string };

export function SiteNetworks() {
  const can = useCan();
  const l = useLoad(() => api<{ groups: Grp[]; note: string }>("/api/reach/networks"), []);
  const [m, setM] = useState<M>(null);
  const [busy, submit] = useSubmit();
  const scan = () => submit(async () => {
    setM(null);
    try { const r = await api<{ checked: number; errors: number; new: number }>("/api/reach/networks/scan", { method: "POST", body: {} }); setM({ k: "ok", t: `فُحصت ${r.checked} صفحة رئيسية${r.errors ? `، وتعذّر ${r.errors}` : ""}.` }); l.reload(); }
    catch (x) { setM(err(x)); }
  });
  return (
    <section className="card" data-site-networks aria-label="مواقع يديرها الطرف نفسه">
      <h2>مواقع يديرها الطرف نفسه؟</h2>
      <span className="mu">مواقع تشترك في حساب إعلانات أو تحليلات أو رمز تحقق أو شهادة أمان. {l.data?.note}</span>
      {(can("sources.manage") || can("verdicts.approve") || can("ratings.configure")) && <button className="btn sm" style={{ alignSelf: "flex-start" }} disabled={busy} onClick={scan}>{busy ? "يفحص…" : "افحص الصفحات الرئيسية للمواقع"}</button>}
      <LoadState l={l} what="المجموعات" />
      {l.data && !l.data.groups.length && <span className="mu">لا معرّفات مشتركة بين المواقع حتى الآن.</span>}
      {l.data?.groups.map((g) => (
        <div key={g.kind + g.value} className="row">
          <span className="f"><b>{g.kind_ar}</b> <span className="mu" dir="ltr">{g.value}</span><br />{g.outlets.map((o, i) => <span key={o.id}>{i ? "، " : ""}<Link to={`/ratings/outlets/${o.id}`}>{o.name}</Link></span>)}</span>
          <span className="pill p-warn">{g.strength}</span>
        </div>
      ))}
      <Msg m={m} />
    </section>
  );
}
