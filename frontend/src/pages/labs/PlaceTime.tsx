// «المكان والوقت»: من موقع الصورة وتاريخها واتجاه الظل وطوله، ما الأوقات الممكنة لالتقاطها؟
// الحساب على جهازك دون إنترنت (موقع الشمس)، والنتيجة مؤشر لا يكفي وحده للحكم.
import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { ClaimPicker, type PickedClaim } from "../../components/ClaimPicker";
import { COMPASS, compassAr, dialAngle, isShortMapLink, osmLink, parseLocation } from "../../lib/visual";
import { useCan } from "../../session";
import { DateField } from "../../ui/DateField";
import { WeatherPanel } from "../deskx/Weather";
import "../../styles/visual.css";

type Win = { start: string; end: string; best: string; start_ar: string; end_ar: string; best_ar: string; sun: { elevation: number; azimuth: number } };
type Cmp = { label: string; inside: boolean; minutes: number | null; text: string };
export type PlaceTimeResult = {
  windows: Win[]; comparisons: Cmp[]; steps: string[]; summary: string; map: string; grade_text: string; caution: string;
  day: { sunrise: string | null; noon: string | null; sunset: string | null; max_elevation: number };
  want_elevation: number | null; tolerance: { azimuth: number; elevation: number; precision: string };
};

export const ZONES: [string, string][] = [
  ["Asia/Amman", "الأردن"], ["Asia/Hebron", "فلسطين"], ["Asia/Jerusalem", "القدس"], ["Asia/Damascus", "سوريا"], ["Asia/Beirut", "لبنان"],
  ["Asia/Baghdad", "العراق"], ["Asia/Riyadh", "السعودية والخليج (+3)"], ["Asia/Dubai", "الإمارات وعُمان (+4)"], ["Africa/Cairo", "مصر"],
  ["Africa/Tripoli", "ليبيا"], ["Africa/Tunis", "تونس"], ["Africa/Algiers", "الجزائر"], ["Africa/Casablanca", "المغرب"], ["Africa/Khartoum", "السودان"],
  ["Asia/Aden", "اليمن"], ["Europe/Istanbul", "تركيا"], ["Europe/London", "بريطانيا"], ["Europe/Berlin", "وسط أوروبا"], ["UTC", "توقيت غرينتش"],
];

type Gps = { lat: number; lon: number } | null;

export function PlaceTime({ gps, taken, mediaId }: { gps: Gps; taken: string | null; mediaId?: number }) {
  const can = useCan();
  const [loc, setLoc] = useState({ lat: gps ? String(gps.lat) : "", lon: gps ? String(gps.lon) : "" });
  const [paste, setPaste] = useState("");
  const [pasteMsg, setPasteMsg] = useState("");
  const [day, setDay] = useState(taken ? taken.slice(0, 10) : "");
  const [tz, setTz] = useState("Asia/Amman");
  const [az, setAz] = useState<number | null>(null);
  const [ratio, setRatio] = useState("");
  const [precision, setPrecision] = useState("متوسط");
  const [claimed, setClaimed] = useState("");
  const [r, setR] = useState<PlaceTimeResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [claim, setClaim] = useState<PickedClaim | null>(null);
  const [att, setAtt] = useState<{ claim_id: number } | null>(null);
  const [attErr, setAttErr] = useState("");
  const lat = Number(loc.lat), lon = Number(loc.lon);
  const locOk = loc.lat.trim() !== "" && loc.lon.trim() !== "" && Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180;
  const exifSameDay = !!taken && taken.slice(0, 10) === day;
  const ratioN = ratio.trim() ? Number(ratio) : null;
  const ready = locOk && !!day && (az !== null || (ratioN !== null && ratioN > 0));
  const body = () => ({ lat, lon, date: day, tz, shadow_azimuth: az, shadow_ratio: ratioN, precision,
    claimed: claimed ? `${day}T${claimed}` : null, exif_time: exifSameDay ? taken : null, media_id: mediaId ?? null });

  const onPaste = (v: string) => {
    setPaste(v);
    if (!v.trim()) { setPasteMsg(""); return; }
    const p = parseLocation(v);
    if (p) { setLoc({ lat: String(p[0]), lon: String(p[1]) }); setPasteMsg(`فُهم المكان: ${p[0]}، ${p[1]}`); setR(null); }
    else if (isShortMapLink(v)) setPasteMsg("هذا رابط مختصر. افتحه في المتصفح، ثم انسخ الرابط الطويل من شريط العنوان والصقه هنا.");
    else setPasteMsg("لم نجد إحداثيات في هذا النص. الصق رابط المكان من خرائط Google أو OpenStreetMap أو Apple، أو اكتب رقمين: 31.95, 35.93");
  };
  const run = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(""); setAtt(null);
    try { setR(await api<PlaceTimeResult>("/api/labs/place-time", { method: "POST", body: body() })); }
    catch (x) { setErr((x as Error).message); setR(null); } finally { setBusy(false); }
  };
  const attach = async () => {
    setAttErr("");
    try { setAtt(await api<{ claim_id: number }>("/api/labs/place-time/attach", { method: "POST", body: { ...body(), claim_id: claim!.id } })); }
    catch (x) { setAttErr((x as Error).message); }
  };

  return (
    <form className="pt" onSubmit={run} aria-label="المكان والوقت">
      <span className="mu">متى يمكن أن تكون الصورة التُقطت؟ من مكانها وتاريخها واتجاه الظل وطوله نحسب موقع الشمس على جهازك (دون إنترنت).</span>
      {gps && <span className="msg" role="note">المكان من بيانات الصورة. غيّره إن كانت الشائعة تذكر مكانًا آخر.</span>}
      <label className="fld">الصق رابط المكان من الخريطة، أو الإحداثيات
        <input className="inp" dir="ltr" value={paste} onChange={(e) => onPaste(e.target.value)} placeholder="https://www.google.com/maps/@31.95,35.93,15z" aria-label="رابط المكان أو الإحداثيات" />
      </label>
      {pasteMsg && <span className={parseLocation(paste) ? "mu" : "msg warn"} role="status" style={{ fontSize: 13 }}>{pasteMsg}</span>}
      <div className="two">
        <label className="fld" data-hint="خط العرض: الرقم الأول في خرائط Google.">خط العرض
          <input className="inp" dir="ltr" inputMode="decimal" value={loc.lat} onChange={(e) => { setLoc({ ...loc, lat: e.target.value }); setR(null); }} aria-label="خط العرض" placeholder="31.95" /></label>
        <label className="fld" data-hint="خط الطول: الرقم الثاني في خرائط Google.">خط الطول
          <input className="inp" dir="ltr" inputMode="decimal" value={loc.lon} onChange={(e) => { setLoc({ ...loc, lon: e.target.value }); setR(null); }} aria-label="خط الطول" placeholder="35.93" /></label>
      </div>
      {locOk && <a href={osmLink(lat, lon)} target="_blank" rel="noreferrer noopener" style={{ fontSize: 13 }}>افتح المكان في OpenStreetMap</a>}
      <div className="two">
        <DateField label="تاريخ الصورة" value={day} onChange={(v) => { setDay(v); setR(null); }} />
        <label className="fld" data-hint="توقيت البلد الذي التُقطت فيه الصورة، لتظهر الساعات بتوقيته المحلي.">توقيت البلد
          <select className="inp" value={tz} onChange={(e) => { setTz(e.target.value); setR(null); }} aria-label="توقيت البلد">
            {ZONES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select></label>
      </div>
      <fieldset style={{ border: 0, padding: 0, margin: 0, display: "flex", flexDirection: "column", gap: 6 }}>
        <legend style={{ fontWeight: 600, fontSize: 13, padding: 0 }}>اتجاه الظل في الصورة</legend>
        <span className="mu" style={{ fontSize: 12 }}>حدّد الشمال في الصورة من معلم تعرفه على الخريطة، ثم اتجاه الظل من قاعدة الشيء إلى طرف ظله. اضغط على القرص أو استعمل الأسهم.</span>
        <div className="pt-dial">
          <Dial value={az} onChange={(v) => { setAz(v); setR(null); }} />
          <div className="side">
            <label className="fld">بالدرجات (0 شمال، 90 شرق)
              <input className="inp" type="number" min={0} max={360} dir="ltr" value={az ?? ""} aria-label="اتجاه الظل بالدرجات"
                     onChange={(e) => { setAz(e.target.value === "" ? null : Math.max(0, Math.min(360, Number(e.target.value)))); setR(null); }} placeholder="لا أعرف" /></label>
            <select className="inp" aria-label="اتجاه الظل بالكلمات" value={az === null ? "" : String(COMPASS.find(([, d]) => d === az)?.[1] ?? "")}
                    onChange={(e) => { setAz(e.target.value === "" ? null : Number(e.target.value)); setR(null); }}>
              <option value="">{az === null ? "اختر اتجاهًا…" : `${compassAr(az)} تقريبًا`}</option>
              {COMPASS.map(([n, d]) => <option key={d} value={d}>{n}</option>)}
            </select>
            {az !== null && <button type="button" className="btn sm" onClick={() => { setAz(null); setR(null); }}>لا أعرف الاتجاه</button>}
          </div>
        </div>
      </fieldset>
      <div className="two">
        <label className="fld" data-hint="طول الظل مقسومًا على ارتفاع الشيء. ظل بطول الشخص = 1، ضعف طوله = 2، نصفه = 0.5.">طول الظل ÷ ارتفاع الشيء
          <input className="inp" type="number" min={0.01} max={50} step={0.01} dir="ltr" value={ratio} onChange={(e) => { setRatio(e.target.value); setR(null); }} aria-label="طول الظل مقسومًا على ارتفاع الشيء" placeholder="مثال: 1" /></label>
        <label className="fld" data-hint="كم أنت واثق من قياسك؟ «تقريبي» يعطي أوقاتًا أوسع.">دقة قياسك
          <select className="inp" value={precision} onChange={(e) => { setPrecision(e.target.value); setR(null); }} aria-label="دقة القياس">
            <option value="دقيق">دقيق</option><option value="متوسط">متوسط</option><option value="تقريبي">تقريبي</option>
          </select></label>
      </div>
      <label className="fld">الوقت المدّعى (اختياري)
        <input className="inp" type="time" value={claimed} onChange={(e) => { setClaimed(e.target.value); setR(null); }} aria-label="الوقت المدّعى" /></label>
      {taken && !exifSameDay && day && <span className="mu" style={{ fontSize: 12 }}>وقت الالتقاط في بيانات الصورة في يوم آخر، فلا يُقارن به.</span>}
      <button className="btn pri" disabled={!ready || busy}>{busy ? "يُحسب…" : "احسب الأوقات المحتملة"}</button>
      {!ready && <span className="mu" style={{ fontSize: 12 }}>يلزم: المكان، والتاريخ، واتجاه الظل أو طوله.</span>}
      {err && <div className="msg err" role="alert">{err}</div>}
      {locOk && day && <WeatherPanel lat={lat} lon={lon} day={day} tz={tz} claimed={claimed} />}
      {r && (
        <div className="pt-win" role="status" aria-label="نتيجة المكان والوقت">
          <span className="pill p-ac" style={{ alignSelf: "flex-start" }}>{r.grade_text}</span>
          {r.windows.length ? <b>الأوقات المحتملة في ذلك اليوم:</b> : <div className="msg warn">لا وقت في ذلك اليوم يتفق مع الظل المقيس.</div>}
          {r.windows.map((w) => (
            <div key={w.start} className="row" data-window>
              <span className="f">من <b>{w.start_ar}</b> إلى <b>{w.end_ar}</b><br /><span className="mu">أقربها {w.best_ar} · ارتفاع الشمس {Math.round(w.sun.elevation)}°</span></span>
            </div>
          ))}
          {r.comparisons.map((c) => <div key={c.label} className={`msg ${c.inside ? "ok" : "warn"}`} data-compare>{c.text}</div>)}
          <span className="mu" style={{ fontSize: 12 }}>{r.caution}</span>
          <details>
            <summary className="mu">كيف حُسب؟</summary>
            <ol className="pt-steps">{r.steps.map((s) => <li key={s}>{s}</li>)}</ol>
          </details>
          {can("claims.create") && (
            <div style={{ display: "flex", flexDirection: "column", gap: 6, marginTop: 6 }}>
              <ClaimPicker value={claim} onChange={(c) => { setClaim(c); setAtt(null); }} label="أرفق الحساب دليلًا في شائعة" />
              <button type="button" className="btn" disabled={!claim} onClick={attach} style={{ alignSelf: "flex-start" }}>أرفق بالشائعة</button>
              {att && <div className="msg ok" role="status">أُرفق الحساب دليلًا بدرجة «{r.grade_text}». <Link to={`/claims/${att.claim_id}`}>افتح بطاقة الشائعة</Link></div>}
              {attErr && <div className="msg err" role="alert">{attErr}</div>}
            </div>
          )}
        </div>
      )}
    </form>
  );
}

/** قرص بوصلة بسيط: الشمال للأعلى، والسهم يشير إلى اتجاه الظل. */
export function Dial({ value, onChange, size = 132 }: { value: number | null; onChange: (v: number) => void; size?: number }) {
  const ref = useRef<SVGSVGElement>(null);
  const drag = useRef(false);
  const c = size / 2, rr = c - 14;
  const set = (ev: React.PointerEvent) => {
    const b = ref.current!.getBoundingClientRect();
    onChange(dialAngle(ev.clientX - b.left - b.width / 2, ev.clientY - b.top - b.height / 2));
  };
  const rad = ((value ?? 0) * Math.PI) / 180;
  const tip = { x: c + Math.sin(rad) * rr, y: c - Math.cos(rad) * rr };
  return (
    <svg ref={ref} width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="slider" tabIndex={0} aria-label="قرص اتجاه الظل"
         aria-valuemin={0} aria-valuemax={359} aria-valuenow={value ?? undefined} aria-valuetext={value === null ? "غير محدد" : `${value} درجة، ${compassAr(value)}`}
         onPointerDown={(e) => { drag.current = true; (e.target as Element).setPointerCapture?.(e.pointerId); set(e); }}
         onPointerMove={(e) => { if (drag.current) set(e); }} onPointerUp={() => { drag.current = false; }}
         onKeyDown={(e) => {
           const step = e.shiftKey ? 15 : 5;
           if (e.key === "ArrowRight" || e.key === "ArrowUp") { e.preventDefault(); onChange(((value ?? 0) + step) % 360); }
           if (e.key === "ArrowLeft" || e.key === "ArrowDown") { e.preventDefault(); onChange(((value ?? 0) - step + 360) % 360); }
         }}>
      <circle cx={c} cy={c} r={c - 2} fill="var(--sf)" stroke="var(--bd)" strokeWidth={2} />
      {[0, 45, 90, 135, 180, 225, 270, 315].map((d) => {
        const a = (d * Math.PI) / 180, r1 = c - 4, r2 = d % 90 ? c - 9 : c - 12;
        return <line key={d} x1={c + Math.sin(a) * r1} y1={c - Math.cos(a) * r1} x2={c + Math.sin(a) * r2} y2={c - Math.cos(a) * r2} stroke="var(--mu)" strokeWidth={d % 90 ? 1 : 2} />;
      })}
      <text x={c} y={24} textAnchor="middle" fontSize={12} fill="var(--tx)" fontWeight={700}>ش</text>
      <text x={size - 22} y={c + 4} textAnchor="middle" fontSize={11} fill="var(--mu)">شرق</text>
      <text x={c} y={size - 16} textAnchor="middle" fontSize={11} fill="var(--mu)">ج</text>
      <text x={22} y={c + 4} textAnchor="middle" fontSize={11} fill="var(--mu)">غرب</text>
      {value !== null && <>
        <line x1={c} y1={c} x2={tip.x} y2={tip.y} stroke="var(--ac)" strokeWidth={4} strokeLinecap="round" />
        <circle cx={tip.x} cy={tip.y} r={5} fill="var(--ac)" />
      </>}
      <circle cx={c} cy={c} r={5} fill="var(--tx)" />
    </svg>
  );
}
