// الشاشة 7: مختبر الصور والفيديو. أولًا «من أين جاءت الصورة؟» (هل رأيناها من قبل، البحث العكسي، الإرفاق بالادّعاء)،
// ثم الفحوص بجملة واحدة لكل فحص، والفنية منها خلف «تفاصيل فنية».
import { useEffect, useState } from "react";
import { isNotFound, NotFound } from "../../ui/LoadState";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../../api";
import { fmtDateTimeAr } from "../../lib/i18n";
import { ReverseSearch } from "../../components/ReverseSearch";
import { ClaimPicker, type PickedClaim } from "../../components/ClaimPicker";
import { SeenBefore } from "../../components/SeenBefore";
import { useCan } from "../../session";
import { type Attached, Checks, fileUrl, fmt, gradePill, gradeText, hasText, labPath, labTools, type LabTools, mapUrl, mmss, type Media,
  type Recent, UploadForm, useClaimPrefill, Verdict } from "./common";
import { Keyframes } from "./Keyframes";
import { PlaceTime } from "./PlaceTime";
import { Sealed } from "../../ui/Sealed";
import { ImageExtras, TipLocationGate } from "../reach/Reach";
import { GraphicGuard, GraphicToggle } from "../newsroom/Widgets";

const ENGINE_NAMES = ["Google Lens", "TinEye", "Yandex", "Bing", "غير ذلك"];

/** «وجدتُها منشورة قبل…»: بعد البحث العكسي يلصق الصحفي رابط المنشور الأقدم وتاريخه، فيصير دليلًا مربوطًا بالصورة. */
function FoundEarlier({ m, claim, onSaved }: { m: Media; claim: PickedClaim | null; onSaved: (m: Media) => void }) {
  const [open, setOpen] = useState(false);
  const [url, setUrl] = useState("");
  const [date, setDate] = useState("");
  const [engine, setEngine] = useState(ENGINE_NAMES[0]);
  const [msg, setMsg] = useState<{ ok: boolean; text: string; cid?: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const save = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setMsg(null);
    try {
      const r = await api<{ grade?: string; text?: string; claim_id?: number }>(`/api/labs/media/${m.id}/found-earlier`,
        { method: "POST", body: { url: url.trim(), date: date.trim(), engine, ...(claim ? { claim_id: claim.id } : {}) } });
      setMsg({ ok: true, text: r.claim_id ? `أُرفق دليلًا بالشائعة #${r.claim_id} بدرجة «${r.grade}»: ${r.text}.` : "حُفظ مع الصورة. اختر شائعة ليُرفق دليلًا بها.", cid: r.claim_id });
      setUrl(""); setDate(""); setOpen(false);  // يُطوى النموذج بعد الحفظ؛ «وجدتُها منشورة قبل…» يفتحه لمنشور آخر
      onSaved(await api<Media>(`/api/labs/media/${m.id}`));
    } catch (x) { setMsg({ ok: false, text: (x as Error).message }); } finally { setBusy(false); }
  };
  return (
    <div className="found-earlier">
      {(m.found_earlier ?? []).map((f) => (
        <div key={f.url} className="row" style={{ fontSize: 13 }}>
          <span className="f">وُجدت منشورة في {f.date.split("-").reverse().map(Number).join("/")}{f.engine ? ` (${f.engine})` : ""} ·{" "}
            <a href={f.url} target="_blank" rel="noreferrer noopener" dir="ltr">{f.url.slice(0, 60)}</a></span>
        </div>
      ))}
      {!open ? <button type="button" className="btn sm" onClick={() => setOpen(true)}>وجدتُها منشورة قبل…</button> : (
        <form onSubmit={save} style={{ display: "flex", flexDirection: "column", gap: 6 }} aria-label="وجدتُها منشورة قبل">
          <span className="mu" style={{ fontSize: 12 }}>الصق رابط المنشور الأقدم الذي وجدته وتاريخ نشره.{claim ? ` سيُرفق دليلًا بالشائعة #${claim.id}.` : " اختر الشائعة أعلاه ليُرفق دليلًا بها."}</span>
          <input className="inp" dir="ltr" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://…" aria-label="رابط المنشور الأقدم" required />
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            <input className="inp" style={{ flex: "1 1 120px" }} value={date} onChange={(e) => setDate(e.target.value)} placeholder="يوم/شهر/سنة، مثل 15/3/2024" aria-label="تاريخ النشر" required />
            <select className="inp" style={{ flex: "1 1 120px" }} value={engine} onChange={(e) => setEngine(e.target.value)} aria-label="أين وجدتها">
              {ENGINE_NAMES.map((x) => <option key={x}>{x}</option>)}
            </select>
          </div>
          <div style={{ display: "flex", gap: 6 }}>
            <button className="btn sm pri" disabled={busy || !url.trim() || !date.trim()}>{busy ? "يُحفظ…" : "احفظ"}</button>
            <button type="button" className="btn sm" onClick={() => setOpen(false)}>إلغاء</button>
          </div>
        </form>
      )}
      {msg && <div className={`msg ${msg.ok ? "ok" : "err"}`} role="status">{msg.text}{msg.cid ? <> <Link to={`/claims/${msg.cid}`}>افتح البطاقة</Link></> : null}</div>}
    </div>
  );
}

/** «من أين جاءت الصورة؟»: هل رأيناها من قبل، البحث العكسي، الفحوص الخارجية بضغطة، والإرفاق بالادّعاء. */
function Origin({ m, claimId, tools, onChange }: { m: Media; claimId?: number; tools: LabTools | null; onChange: (m: Media) => void }) {
  const can = useCan();
  const [claim, setClaim] = useState<PickedClaim | null>(null);
  // فُتح من «آخر الفحوص» والملف نفسه دليل في شائعة واحدة: تُختار هي، فلا يضيع «وجدتُها منشورة قبل…»
  const exact = (m.seen_before ?? []).filter((x) => x.exact);
  const onlyClaim = !claimId && exact.length > 0 && exact.every((x) => x.claim_id === exact[0].claim_id) ? exact[0].claim_id : undefined;
  useClaimPrefill(claimId ?? onlyClaim, setClaim);
  const [res, setRes] = useState<(Attached & { cid: number }) | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState("");
  const attach = async () => {
    setErr(""); setRes(null);
    try { const r = await api<Attached>(`/api/labs/media/${m.id}/attach`, { method: "POST", body: { claim_id: claim!.id } }); setRes({ ...r, cid: claim!.id }); }
    catch (x) { setErr((x as Error).message); }
  };
  const act = async (what: string, fn: () => Promise<void>) => { setBusy(what); setErr(""); try { await fn(); } catch (x) { setErr((x as Error).message); } finally { setBusy(""); } };
  const image = m.kind === "image";
  const pubUrl = m.origin === "share" && !/\.(jpe?g|png|webp|gif|bmp|avif|heic)(\?|#|$)/i.test(m.url || "") ? "" : m.url;
  return (
    <section className="card" aria-label="من أين جاءت الصورة" data-origin>
      <h2>{image ? "من أين جاءت الصورة؟" : "من أين جاء الفيديو؟"}</h2>
      <SeenBefore matches={m.seen_before} />
      {m.confidential_seen && <span className="mu" data-confidential-seen>{m.confidential_seen}</span>}
      {m.case_id && <span className="pill p-warn" style={{ alignSelf: "flex-start" }}>مادة تحقيق سري: لفريقه وحده</span>}
      {!m.seen_before?.length && <span className="mu" style={{ fontSize: 13 }}>لم نجد هذا الملف ولا صورة شبيهة جدًا به دليلًا في شائعة سابقة.</span>}
      {image && <>
        <span className="mu">ابحث عنها في محركات البحث العامة: إن ظهرت منشورة قبل التاريخ المدّعى فهي أقدم مما يُقال.</span>
        <ReverseSearch url={pubUrl} sha={m.sha256} name={m.filename || "صورة"} />
      </>}
      {!image && <span className="mu">ابحث عن أصل الفيديو بلقطاته المفتاحية أدناه: لكل لقطة «ابحث عن أصل الصورة».</span>}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <a className="btn sm" href="https://deepmind.google/models/synthid/" target="_blank" rel="noreferrer noopener" data-ext="synthid" title="صفحة خارجية من Google: ترفع الصورة إليها بنفسك إن أردت؛ البرنامج لا يرسلها">افحص في SynthID Detector</a>
        <a className="btn sm" href="https://contentcredentials.org/verify" target="_blank" rel="noreferrer noopener" data-ext="c2pa-verify">تحقق من شهادة المحتوى (Content Credentials Verify)</a>
      </div>
      <span className="mu" style={{ fontSize: 12 }}>الصفحتان خارجيتان تفتحان في تبويب جديد، ولا يُرفع إليهما شيء إلا إن رفعته أنت بيدك.</span>
      {image && (tools?.detectors.length ?? 0) > 0 && (
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <button type="button" className="btn sm" disabled={!!busy} onClick={() => act("ai", async () => onChange(await api<Media>(`/api/labs/media/${m.id}/ai-detect`, { method: "POST" })))}>
            {busy === "ai" ? "يُسأل الكاشف…" : "اسأل كاشف التوليد"}</button>
          <span className="mu" style={{ fontSize: 12, flex: "1 1 200px" }}>تُرسل الصورة إلى {tools!.detectors.map((d) => d.name).join("، ")} (أضافه المدير). النتيجة مؤشر فقط.</span>
        </div>
      )}
      {tools?.tsa && (
        <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} disabled={!!busy}
          onClick={() => act("stamp", async () => { const s = await api<{ text: string }>("/api/labs/stamp", { method: "POST", body: { kind: "media", id: m.id } }); setNote(s.text); })}>
          {busy === "stamp" ? "يُختم…" : "اختم البصمة زمنيًا"}</button>
      )}
      {can("claims.create") && <>
        <ClaimPicker value={claim} onChange={(c) => { setClaim(c); setRes(null); }} label="اختر الشائعة" />
        <button className="btn pri" style={{ alignSelf: "flex-start" }} disabled={!claim} onClick={attach}>أرفق بالشائعة</button>
      </>}
      {res && (
        <div className="msg ok" role="status">
          {res.already ? `الملف مرفق بالشائعة #${res.cid} من قبل، بدرجة «${res.grade_text}».` : `أُرفق بالشائعة #${res.cid} بدرجة «${res.grade_text}».`}{" "}
          <Link to={`/claims/${res.cid}`}>افتح بطاقة الشائعة</Link>
          {res.date_check && <div className={res.date_check.older ? "msg warn" : "mu"} style={{ marginTop: 6 }}>{res.date_check.text}</div>}
        </div>
      )}
      {note && <div className="msg ok" role="status">{note}</div>}
      {image && <FoundEarlier m={m} claim={claim} onSaved={onChange} />}
      {err && <div className="msg err" role="alert">{err}</div>}
    </section>
  );
}

const gpsRow = (gps: { lat: number; lon: number }) => (
  <div className="row">
    <span className="f">موقع الالتقاط<br /><span className="mu" dir="ltr" style={{ fontSize: 12 }}>{gps.lat}, {gps.lon}</span></span>
    <a className="btn sm" href={mapUrl(gps)} target="_blank" rel="noreferrer noopener">افتح في الخريطة</a>
  </div>
);

export function MediaLab() {
  const { id } = useParams();
  const nav = useNavigate();
  const loc = useLocation();
  const [sp] = useSearchParams();
  const claimId = Number(sp.get("claim")) || undefined;
  const caseId = Number(sp.get("case")) || undefined;  // من صفحة تحقيق: المادة لفريق التحقيق وحده
  const reused = !!(loc.state as { reused?: boolean } | null)?.reused;
  const [m, setM] = useState<Media | null>(null);
  const [recent, setRecent] = useState<Recent[]>([]);
  const [heat, setHeat] = useState(false);
  const [tools, setTools] = useState<LabTools | null>(null);
  useEffect(() => { labTools().then(setTools); }, []);
  useEffect(() => { api<Recent[]>("/api/labs/media").then((r) => setRecent(r.filter((x) => x.kind !== "audio"))).catch(() => {}); }, [m?.id]);
  const [missing, setMissing] = useState(false);
  useEffect(() => {
    setMissing(false);
    if (!id) { setM(null); return; }
    if (!/^\d+$/.test(id)) { setM(null); setMissing(true); return; }
    api<Media>(`/api/labs/media/${id}`).then(setM).catch((e) => { setM(null); if (isNotFound(e)) setMissing(true); });
  }, [id]);
  const check = (k: string) => m?.checks.find((c) => c.check === k);
  const ela = check("ela"), arch = check("archive"), ocr = check("ocr"), exif = check("exif");
  const gps: { lat: number; lon: number } | null = exif?.result.gps?.lat != null ? exif.result.gps : null;
  const taken: string | null = exif?.result.taken_at ?? null;
  const saved: string | null = exif?.result.saved_at ?? null;
  const tags = Object.entries(exif?.result.tags ?? {});
  // الصوت مكانه مختبر الصوت: نحوّل إليه بدل رفض الملف
  const done = (x: Media) => nav(labPath(x, claimId), { state: x.reused ? { reused: true } : undefined });

  if (missing) return <NotFound what="الملف" back="/media-lab" backLabel="إلى الصور والفيديو" />;
  return (
    <div className="cols">
      <div className="grow">
        {!m && caseId && <div className="msg" role="note" data-case-upload>ما ترفعه هنا لتحقيق سري: يراه فريق التحقيق وحده، ولا يظهر في «آخر الفحوص» لغيرهم.</div>}
        {!m && <UploadForm accept="image/*,video/*,audio/*" label="افحص صورة أو فيديو أو تسجيلًا" sample={!caseId} caseId={caseId} onDone={done} />}
        {m && (
          <>
            <section className="card">
              <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                <h2 style={{ flex: 1 }}>{m.filename || (m.kind === "video" ? "فيديو" : "صورة")}</h2>
                <button className="btn sm" onClick={() => nav(claimId ? `/media-lab?claim=${claimId}` : "/media-lab")}>ملف جديد</button>
              </div>
              <GraphicGuard sha256={m.sha256}>
              {m.kind === "image" && (
                <div style={{ position: "relative" }}>
                  <img src={heat && ela?.result.heatmap ? fileUrl(ela.result.heatmap) : fileUrl(m.sha256)} alt="معاينة الملف"
                       style={{ maxWidth: "100%", maxHeight: 420, borderRadius: 8, display: "block" }} />
                </div>
              )}
              {m.kind === "video" && <video src={fileUrl(m.sha256)} controls muted style={{ maxWidth: "100%", maxHeight: 420 }} />}
              </GraphicGuard>
              <GraphicToggle sha256={m.sha256} />
              <div className="mu" style={{ fontSize: 12 }}>
                {m.kind === "video" ? `${mmss(m.duration)} · ` : ""}{m.width}×{m.height} · أُرشف {fmt(m.seen_at)}
                {m.url ? <> · المصدر: <a href={m.url} target="_blank" rel="noreferrer noopener">رابط</a></> : " · رفع يدوي"} · <Sealed hash={m.sha256} />
              </div>
              {reused && <div className="msg" role="note">هذا الملف نفسه فُحص من قبل، فعُرضت نتيجته المحفوظة.</div>}
              {ela?.result.heatmap && <label style={{ fontSize: 13 }}><input type="checkbox" checked={heat} onChange={(e) => setHeat(e.target.checked)} /> اعرض خريطة مواضع التعديل المحتملة (مؤشر فقط)</label>}
            </section>
            {(m.kind === "image" || m.kind === "video") && <Origin key={m.id} m={m} claimId={claimId} tools={tools} onChange={setM} />}
            {m.kind === "image" && <ImageExtras m={m} onChange={() => api<Media>(`/api/labs/media/${m.id}`).then(setM)} />}
            {m.kind === "image" && (taken || saved || gps) && (
              <section className="card" aria-label="متى وأين التُقطت">
                <h2>متى وأين التُقطت (حسب بيانات الصورة)</h2>
                {taken && <div className="row"><span className="f">تاريخ الالتقاط</span><b>{fmtDateTimeAr(taken)}</b></div>}
                {!taken && saved && <div className="row"><span className="f">آخر حفظ للملف<br /><span className="mu" style={{ fontSize: 12 }}>ليس تاريخ التقاط: يكتبه برنامج التحرير عند الحفظ، وهو أضعف.</span></span><b>{fmtDateTimeAr(saved)}</b></div>}
                {gps && (m.origin === "tip" ? <TipLocationGate mid={m.id}>{gpsRow(gps)}</TipLocationGate> : gpsRow(gps))}
                <span className="mu" style={{ fontSize: 12 }}>البيانات الوصفية تُعدَّل بسهولة وتحذفها أغلب المنصات: مؤشر لا يكفي وحده للحكم.</span>
              </section>
            )}
            {m.kind === "video" && <Keyframes m={m} onChange={setM} />}
            <Checks m={m} />
            {(arch?.result.matches?.length ?? 0) > 0 && (
              <section className="card">
                <h2>النسخ في الأرشيف</h2>
                {arch!.result.matches.map((x: { media_id: number; seen_at: string; distance: number; url: string; exact: boolean }) => (
                  <div key={x.media_id} className="row">
                    <span className="f">رُصدت {fmt(x.seen_at)} · {x.exact ? "مطابقة تامة" : `فرق البصمة ${x.distance}/64`}</span>
                    <button className="btn sm" onClick={() => nav(`/media-lab/${x.media_id}`)}>افتح</button>
                  </div>
                ))}
              </section>
            )}
            {(hasText(ocr?.result.text) || tags.length > 0) && (
              <section className="card">
                {hasText(ocr?.result.text) && <><h2>النص في الصورة</h2>
                  <p style={{ whiteSpace: "pre-wrap" }} dir="auto">{Array.isArray(ocr!.result.lines) && (ocr!.result.lines as string[]).length ? (ocr!.result.lines as string[]).join("\n") : ocr!.result.text}</p>
                  {Array.isArray(ocr!.result.check_numbers) && (ocr!.result.check_numbers as string[]).length > 0 &&
                    <div className="msg warn" role="status" data-check-numbers>تحقق من هذا الرقم يدويًا: {(ocr!.result.check_numbers as string[]).join("، ")} (قراءة غير مؤكدة)</div>}</>}
                {tags.length > 0 && (
                  <details>
                    <summary className="mu">كل البيانات الوصفية ({tags.length})</summary>
                    {tags.map(([k, v]) => <div key={k} className="row"><span className="f mu" dir="ltr">{k}</span><span dir="ltr">{String(v)}</span></div>)}
                  </details>
                )}
              </section>
            )}
          </>
        )}
      </div>
      <div className="side">
        {m && <Verdict m={m} attach={m.kind === "audio"} claimId={claimId} />}
        {(!m || m.kind !== "audio") && (
          <details className="card" open={!!gps} data-place-time>
            <summary style={{ cursor: "pointer", fontWeight: 700 }}>المكان والوقت (الشمس والظل)</summary>
            <PlaceTime key={`${m?.id ?? 0}`} gps={gps} taken={taken} mediaId={m?.id} />
          </details>
        )}
        <section className="card">
          <h2>آخر الفحوص</h2>
          {!recent.length && <span className="mu">لا فحوص بعد. ارفع ملفًا، أو اضغط «جرّب بمثال» لترى كيف تظهر النتائج.</span>}
          {recent.map((r) => (
            <div key={r.id} className="row">
              <span className="f">{r.filename || r.kind}<br /><span className="mu">{fmt(r.seen_at)}</span></span>
              <span className={`pill ${gradePill(r.grade)}`}>{r.grade === "مؤشر" ? "مؤشر" : gradeText(r.grade)}</span>
              <button className="btn sm" onClick={() => nav(`/media-lab/${r.id}`)}>افتح</button>
            </div>
          ))}
        </section>
      </div>
    </div>
  );
}
