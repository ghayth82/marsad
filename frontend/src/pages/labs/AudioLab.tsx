// الشاشة 8: مختبر الصوت.
import { useEffect, useState } from "react";
import { isNotFound, NotFound } from "../../ui/LoadState";
import { NavLink, useNavigate, useParams } from "react-router-dom";
import { api, apiForm } from "../../api";
import { Checks, fileUrl, fmt, gradePill, gradeText, labPath, mmss, type Media, type Recent, UploadForm, Verdict } from "./common";
import { Sealed } from "../../ui/Sealed";
import { useFeatures } from "../../lib/features";

type Cmp = { similarity: number; offset_s: number; verdict: string; grade: string };

/** «الصوت»: فحص التسجيل وتفريغ التسجيلات في مكان واحد (التفريغ كان تحت «أدوات التحقق»). */
export function AudioNav() {
  const { shown } = useFeatures();
  return (
    <nav className="tabs" aria-label="الصوت">
      <NavLink to="/audio-lab" end className={({ isActive }) => (isActive ? "on" : "")}>افحص تسجيلًا</NavLink>
      <NavLink to="/tools/transcripts" className={({ isActive }) => (isActive ? "on" : "")}>تفريغ التسجيلات</NavLink>
      {shown("/live-session") && <NavLink to="/live-session" className={({ isActive }) => (isActive ? "on" : "")}>جلسة مباشرة</NavLink>}
      {shown("/audio-sources") && <NavLink to="/audio-sources" className={({ isActive }) => (isActive ? "on" : "")}>البث الصوتي</NavLink>}
    </nav>
  );
}

export function AudioLab() {
  const { id } = useParams();
  const nav = useNavigate();
  const [m, setM] = useState<Media | null>(null);
  const [recent, setRecent] = useState<Recent[]>([]);
  const [other, setOther] = useState("");
  const [cmp, setCmp] = useState<Cmp | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { api<Recent[]>("/api/labs/media?kind=audio").then(setRecent).catch(() => {}); }, [m?.id]);
  const [missing, setMissing] = useState(false);
  useEffect(() => {
    setCmp(null); setMissing(false);
    if (!id) { setM(null); return; }
    if (!/^\d+$/.test(id)) { setM(null); setMissing(true); return; }
    api<Media>(`/api/labs/media/${id}`).then(setM).catch((e) => { setM(null); if (isNotFound(e)) setMissing(true); });
  }, [id]);
  const splice = m?.checks.find((c) => c.check === "splice");
  const tr = m?.checks.find((c) => c.check === "transcript");
  const compare = async () => {
    setErr("");
    const f = new FormData(); f.append("a", String(m!.id)); f.append("b", other);
    try { setCmp(await apiForm<Cmp>("/api/labs/audio/compare", f)); } catch (x) { setErr((x as Error).message); }
  };
  const peaks: number[] = splice?.result.peaks ?? [];
  const max = Math.max(0.01, ...peaks);

  if (missing) return <NotFound what="التسجيل" back="/audio-lab" backLabel="إلى الصوت" />;
  return (
    <div className="cols">
      <div className="grow">
        {!m && <AudioNav />}
        {!m && <UploadForm accept="audio/*,video/*,image/*" label="افحص تسجيلًا صوتيًا" onDone={(x) => nav(labPath(x))} />}
        {m && (
          <>
            <section className="card">
              <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                <h2 style={{ flex: 1 }}>{m.filename || "تسجيل"}</h2>
                <button className="btn sm" onClick={() => nav("/audio-lab")}>تسجيل جديد</button>
              </div>
              <svg viewBox={`0 0 ${peaks.length * 3} 60`} preserveAspectRatio="none" style={{ width: "100%", height: 80 }} role="img" aria-label="موجة الصوت">
                {peaks.map((p, i) => <rect key={i} x={i * 3} y={30 - (p / max) * 28} width={2} height={Math.max(1, (p / max) * 56)} fill="var(--ac)" />)}
                {(splice?.result.points ?? []).map((p: { t: number }) => (
                  <rect key={p.t} x={(p.t / Math.max(m.duration, 0.1)) * peaks.length * 3} y={0} width={2.5} height={60} fill="var(--bad)" />
                ))}
              </svg>
              {mergeMarks(splice?.result.points ?? []).shown.map((p) => (
                <div key={p.t} className="mu" style={{ fontSize: 12 }}><span style={{ color: "var(--bad)" }}>■</span> نقطة قص محتملة عند {mmss(p.t)} ({p.reason}){p.n > 1 ? ` · ${p.n} علامات في الثانية نفسها` : ""}</div>
              ))}
              {mergeMarks(splice?.result.points ?? []).more > 0 && <div className="mu" style={{ fontSize: 12 }}>و{mergeMarks(splice?.result.points ?? []).more} مواضع أخرى على الموجة.</div>}
              <audio src={fileUrl(m.sha256)} controls style={{ width: "100%" }} />
              <div className="mu" style={{ fontSize: 12 }}>{mmss(m.duration)} · أُرشف {fmt(m.seen_at)} · <Sealed hash={m.sha256} /></div>
            </section>
            <section className="card">
              <h2>{tr?.result.available ? "تفريغ الكلام إلى نص" : "تفريغ الكلام إلى نص (غير مفعّل بعد)"}</h2>
              {tr?.result.segments?.length ? tr.result.segments.map((s: { start: number; speaker: string; text: string }, i: number) => (
                <div key={i} className="row"><span className="mu" dir="ltr" style={{ width: 44 }}>{mmss(s.start)}</span>
                  <span className="f">{s.speaker && <b>المتحدث {s.speaker}: </b>}{s.text}</span></div>
              )) : <span className="mu">{tr?.result.available ? "لم يُعثر على كلام في التسجيل." : "يحوّل الكلام في التسجيل إلى نص بتوقيت كل جملة حين يفعّل المدير التفريغ في «المساعد الذكي». باقي الفحوص تعمل دونه."}</span>}
            </section>
            <Checks m={m} />
          </>
        )}
      </div>
      <div className="side">
        {m && <Verdict m={m} />}
        {m && (
          <section className="card" aria-label="مقارنة تسجيلين">
            <h2>قارن بتسجيل آخر</h2>
            <span className="mu" style={{ fontSize: 12 }}>بصمة صوتية: هل هو التسجيل نفسه (ولو قُصّ أو أعيد ضغطه)؟</span>
            <select className="inp" value={other} onChange={(e) => setOther(e.target.value)} aria-label="التسجيل الآخر">
              <option value="">اختر تسجيلًا…</option>
              {recent.filter((r) => r.id !== m.id).map((r) => <option key={r.id} value={r.id}>{r.filename || `#${r.id}`} · {fmt(r.seen_at)}</option>)}
            </select>
            <button className="btn" disabled={!other} onClick={compare}>قارن</button>
            {err && <div className="msg err">{err}</div>}
            {cmp && <div role="status"><span className={`pill ${gradePill(cmp.grade)}`}>{gradeText(cmp.grade)}</span> {cmp.verdict} — تطابق {Math.round(cmp.similarity * 100)}٪{cmp.similarity >= 0.62 ? `، بإزاحة ${cmp.offset_s} ث` : ""}</div>}
          </section>
        )}
        <section className="card">
          <h2>آخر التسجيلات</h2>
          {!recent.length && <span className="mu">لا تسجيلات بعد. ارفع تسجيلًا من النموذج لتبدأ.</span>}
          {recent.map((r) => (
            <div key={r.id} className="row">
              <span className="f">{r.filename || `#${r.id}`}<br /><span className="mu">{fmt(r.seen_at)}</span></span>
              <button className="btn sm" onClick={() => nav(`/audio-lab/${r.id}`)}>افتح</button>
            </div>
          ))}
        </section>
      </div>
    </div>
  );
}

/** نقاط القص في الثانية نفسها بالسبب نفسه سطر واحد، و10 أسطر على الأكثر (لا ثمانية أسطر «عند 0:01»). */
export function mergeMarks(points: { t: number; reason: string }[], max = 10): { shown: { t: number; reason: string; n: number }[]; more: number } {
  const out: { t: number; reason: string; n: number }[] = [];
  for (const p of [...points].sort((a, b) => a.t - b.t)) {
    const last = out[out.length - 1];
    if (last && Math.floor(last.t) === Math.floor(p.t) && last.reason === p.reason) last.n += 1;
    else out.push({ t: p.t, reason: p.reason, n: 1 });
  }
  return { shown: out.slice(0, max), more: Math.max(0, out.length - max) };
}
