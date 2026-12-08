// الشاشة 7: مختبر الصور والفيديو.
import { useEffect, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { api } from "../../api";
import { fmtDateTimeAr } from "../../lib/i18n";
import { ReverseSearch } from "../../components/ReverseSearch";
import { Checks, fileUrl, fmt, gradePill, gradeText, hasText, labPath, mapUrl, mmss, type Media, type Recent, UploadForm, Verdict } from "./common";
import { Keyframes } from "./Keyframes";
import { PlaceTime } from "./PlaceTime";

export function MediaLab() {
  const { id } = useParams();
  const nav = useNavigate();
  const loc = useLocation();
  const reused = !!(loc.state as { reused?: boolean } | null)?.reused;
  const [m, setM] = useState<Media | null>(null);
  const [recent, setRecent] = useState<Recent[]>([]);
  const [heat, setHeat] = useState(false);
  useEffect(() => { api<Recent[]>("/api/labs/media").then((r) => setRecent(r.filter((x) => x.kind !== "audio"))).catch(() => {}); }, [m?.id]);
  useEffect(() => { if (id) api<Media>(`/api/labs/media/${id}`).then(setM).catch(() => setM(null)); else setM(null); }, [id]);
  const check = (k: string) => m?.checks.find((c) => c.check === k);
  const ela = check("ela"), arch = check("archive"), ocr = check("ocr"), exif = check("exif");
  const gps: { lat: number; lon: number } | null = exif?.result.gps?.lat != null ? exif.result.gps : null;
  const taken: string | null = exif?.result.taken_at ?? null;
  const tags = Object.entries(exif?.result.tags ?? {});
  // الصوت مكانه مختبر الصوت: نحوّل إليه بدل رفض الملف
  const done = (x: Media) => nav(labPath(x), { state: x.reused ? { reused: true } : undefined });

  return (
    <div className="cols">
      <div className="grow">
        {!m && <UploadForm accept="image/*,video/*,audio/*" label="افحص صورة أو فيديو أو تسجيلًا" sample onDone={done} />}
        {m && (
          <>
            <section className="card">
              <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                <h2 style={{ flex: 1 }}>{m.filename || (m.kind === "video" ? "فيديو" : "صورة")}</h2>
                <button className="btn sm" onClick={() => nav("/media-lab")}>ملف جديد</button>
              </div>
              {m.kind === "image" && (
                <div style={{ position: "relative" }}>
                  <img src={heat && ela?.result.heatmap ? fileUrl(ela.result.heatmap) : fileUrl(m.sha256)} alt="معاينة الملف"
                       style={{ maxWidth: "100%", maxHeight: 420, borderRadius: 8, display: "block" }} />
                </div>
              )}
              {m.kind === "video" && <video src={fileUrl(m.sha256)} controls style={{ maxWidth: "100%", maxHeight: 420 }} />}
              <p className="mu" style={{ fontSize: 12 }}>
                {m.kind === "video" ? `${mmss(m.duration)} · ` : ""}{m.width}×{m.height} · البصمة: <span dir="ltr">{m.sha256.slice(0, 4)}…{m.sha256.slice(-3)}</span> · أُرشف {fmt(m.seen_at)}
                {m.url ? <> · المصدر: <a href={m.url} target="_blank" rel="noreferrer noopener">رابط</a></> : " · رفع يدوي"}
              </p>
              {reused && <div className="msg" role="note">هذا الملف نفسه فُحص من قبل، فعُرضت نتيجته المحفوظة.</div>}
              {ela?.result.heatmap && <label style={{ fontSize: 13 }}><input type="checkbox" checked={heat} onChange={(e) => setHeat(e.target.checked)} /> اعرض خريطة تحليل الضغط</label>}
            </section>
            {m.kind === "image" && (taken || gps) && (
              <section className="card" aria-label="متى وأين التُقطت">
                <h2>متى وأين التُقطت (حسب بيانات الصورة)</h2>
                {taken && <div className="row"><span className="f">تاريخ الالتقاط</span><b>{fmtDateTimeAr(taken)}</b></div>}
                {gps && (
                  <div className="row">
                    <span className="f">موقع الالتقاط<br /><span className="mu" dir="ltr" style={{ fontSize: 12 }}>{gps.lat}, {gps.lon}</span></span>
                    <a className="btn sm" href={mapUrl(gps)} target="_blank" rel="noreferrer noopener">افتح في الخريطة</a>
                  </div>
                )}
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
                {hasText(ocr?.result.text) && <><h2>النص في الصورة</h2><p style={{ whiteSpace: "pre-wrap" }}>{ocr!.result.text}</p></>}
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
        {m && <Verdict m={m} />}
        {m && m.kind === "image" && (
          <section className="card" aria-label="البحث عن أصل الصورة">
            <h2>من أين جاءت الصورة؟</h2>
            <span className="mu">ابحث عنها في محركات البحث العامة: إن ظهرت منشورة قبل التاريخ المدّعى فهي أقدم مما يُقال.</span>
            <ReverseSearch url={m.origin === "share" && !/\.(jpe?g|png|webp|gif|bmp|avif|heic)(\?|#|$)/i.test(m.url || "") ? "" : m.url}
              sha={m.sha256} name={m.filename || "صورة"} />
            <a className="btn sm" href="https://deepmind.google/technologies/synthid/" target="_blank" rel="noreferrer noopener" style={{ alignSelf: "flex-start" }}>فحص SynthID (خارجي)</a>
          </section>
        )}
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
