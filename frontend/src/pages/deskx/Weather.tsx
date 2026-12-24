// «طقس ذلك اليوم» في مختبر المكان والوقت: هل أمطرت فعلًا في المكان والتاريخ المدّعى؟ المصدر وشروطه ظاهران دائمًا.
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { ClaimPicker, type PickedClaim } from "../../components/ClaimPicker";
import { useCan } from "../../session";
import { useSubmit } from "../../ui/LoadState";

export type WeatherResult = {
  status: "ok" | "pending" | "offline" | "error"; message?: string; job?: string; source: string; source_name: string; terms: string; terms_url: string;
  date_ar: string; verdict?: string; grade?: string; lines?: string[]; links: { label: string; url: string }[]; caution: string;
};

export function WeatherPanel({ lat, lon, day, tz, claimed }: { lat: number; lon: number; day: string; tz: string; claimed: string }) {
  const can = useCan();
  const [place, setPlace] = useState("");
  const [r, setR] = useState<WeatherResult | null>(null);
  const [err, setErr] = useState("");
  const [claim, setClaim] = useState<PickedClaim | null>(null);
  const [att, setAtt] = useState("");
  const [busy, submit] = useSubmit();
  const body = (job?: string) => ({ lat, lon, date: day, tz, place, claimed: claimed ? `${day}T${claimed}` : null, job: job ?? null });
  const ready = Number.isFinite(lat) && Number.isFinite(lon) && !!day;
  const run = (job?: string) => submit(async () => {
    setErr(""); setAtt("");
    try { setR(await api<WeatherResult>("/api/labs/weather", { method: "POST", body: body(job) })); } catch (x) { setR(null); setErr((x as Error).message); }
  });
  const attach = () => submit(async () => {
    try { const a = await api<{ claim_id: number; grade: string }>("/api/labs/weather/attach", { method: "POST", body: { ...body(r?.job), claim_id: claim!.id } }); setAtt(`أُرفق دليلًا بدرجة «${a.grade}» في الشائعة #${a.claim_id}.`); }
    catch (x) { setErr((x as Error).message); }
  });
  return (
    <section className="pt-weather" aria-label="طقس ذلك اليوم" data-weather style={{ display: "flex", flexDirection: "column", gap: 6, marginTop: 10 }}>
      <b>طقس ذلك اليوم</b>
      <span className="mu" style={{ fontSize: 13 }}>هل أمطرت أو أثلجت فعلًا في هذا المكان في ذلك اليوم؟ مفيد لصور الفيضانات والثلوج «الحديثة».</span>
      <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
        <input className="inp" style={{ flex: "1 1 160px" }} value={place} onChange={(e) => setPlace(e.target.value)} placeholder="اسم المكان (اختياري): وسط عمّان" aria-label="اسم المكان" />
        <button type="button" className="btn" disabled={!ready || busy} onClick={() => run()}>{busy ? "يُجلب…" : "اجلب طقس ذلك اليوم"}</button>
      </div>
      {!ready && <span className="mu" style={{ fontSize: 12 }}>يلزم المكان والتاريخ.</span>}
      {err && <div className="msg err" role="alert">{err}</div>}
      {r && (
        <div role="status" style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          {r.status === "ok" ? <>
            <span className="pill p-ac" style={{ alignSelf: "flex-start" }}>{r.grade}</span>
            <b data-weather-verdict>{r.verdict}</b>
            {r.lines?.map((x) => <span key={x} className="mu">{x}</span>)}
          </> : <div className={`msg ${r.status === "pending" ? "" : "warn"}`}>{r.message}
            {r.status === "pending" && <button type="button" className="btn sm" style={{ marginInlineStart: 8 }} onClick={() => run(r.job)}>اسأل ثانية</button>}</div>}
          <span className="mu" style={{ fontSize: 12 }} data-weather-source>المصدر: {r.source_name}. {r.terms} <a href={r.terms_url} target="_blank" rel="noreferrer noopener">الشروط</a></span>
          <span className="mu" style={{ fontSize: 12 }}>{r.caution}</span>
          <span style={{ fontSize: 13 }}>قارن بـ: {r.links.map((x, i) => <span key={x.url}>{i ? " · " : ""}<a href={x.url} target="_blank" rel="noreferrer noopener">{x.label}</a></span>)}</span>
          {r.status === "ok" && can("claims.create") && <>
            <ClaimPicker value={claim} onChange={setClaim} label="أرفق الطقس دليلًا في شائعة" />
            <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} disabled={!claim || busy} onClick={attach}>أرفق بالشائعة</button>
            {att && <div className="msg ok">{att} {claim && <Link to={`/claims/${claim.id}`}>افتح البطاقة</Link>}</div>}
          </>}
        </div>
      )}
    </section>
  );
}
