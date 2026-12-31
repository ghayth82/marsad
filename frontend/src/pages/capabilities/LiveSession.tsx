// «جلسة مباشرة»: الميكروفون (قطع كل 15 ثانية)، أو تسجيل من مختبر الصوت، أو نص يُكتب أو يُلصق.
// كل جملة بتوقيتها ودرجة «جدارة التحقق» وأسبابها، ومعها «سجّله ادّعاءً». يعمل دون إنترنت بالنماذج المحلية،
// وإن لم يتوفر التفريغ يقال ذلك ويبقى الإدخال اليدوي.
import { Estimate, type Est } from "../../components/Estimate";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, apiForm } from "../../api";
import { fmtDateTimeAr } from "../../lib/i18n";
import { LoadState, useLoad, useSubmit } from "../../ui/LoadState";
import { AudioNav } from "../labs/AudioLab";

type Seg = { id: number; seq: number; start: number; at: string; text: string; reasons: string[]; why: string; score: number; worthy: boolean; claim_id: number | null;
  harm?: number; harm_reasons?: string[]; estimate?: Est | null; harm_estimate?: Est | null };
type Avail = { available: boolean; engine: string; reason: string };
type Sess = { id: number; title: string; source: string; status: string; created_at: string; segments: Seg[]; worthy: number; transcription: Avail };

const CHUNK_MS = 15000;

export function LiveSessions() {
  const { id } = useParams();
  return <div style={{ display: "flex", flexDirection: "column", gap: 14 }}><AudioNav />{id ? <LiveSessionView id={Number(id)} /> : <LiveSessionList />}</div>;
}

function LiveSessionList() {
  const nav = useNavigate();
  const l = useLoad(() => api<{ sessions: Sess[]; transcription: Avail }>("/api/live-sessions"), []);
  const [title, setTitle] = useState("");
  const [mediaId, setMediaId] = useState("");
  const [recs, setRecs] = useState<{ id: number; filename: string; seen_at: string }[]>([]);
  useEffect(() => { api<{ id: number; filename: string; seen_at: string }[]>("/api/labs/media?kind=audio").then(setRecs).catch(() => setRecs([])); }, []);
  const [err, setErr] = useState("");
  const [busy, run] = useSubmit();
  const start = (source: string) => run(async () => {
    setErr("");
    try {
      const s = await api<Sess>("/api/live-sessions", { method: "POST", body: { title, source, media_id: source === "file" ? Number(mediaId) || null : null } });
      nav(`/live-session/${s.id}`);
    } catch (x) { setErr((x as Error).message); }
  });
  return (
    <div className="cols">
      <section className="card grow" aria-labelledby="ls-h">
        <h2 id="ls-h">جلسة مباشرة</h2>
        <span className="mu">تابع مؤتمرًا صحفيًا أو بثًا: الكلام يُفرَّغ جملًا، والجمل التي فيها ما يُفحص (رقم، نسبة، جهة رسمية، حكم مطلق) تُبرز، وتسجّل أي جملة شائعة بتوقيتها.</span>
        {l.data && !l.data.transcription.available && <div className="msg warn" role="status">{l.data.transcription.reason} الجلسة من تسجيل تبدأ فارغة حتى يُوصل محرك التفريغ؛ يمكنك كتابة الجمل أو لصقها فيها.</div>}
        <label className="fld">عنوان الجلسة<input className="inp" value={title} placeholder="مثلًا: المؤتمر الصحفي لوزارة الصحة" onChange={(e) => setTitle(e.target.value)} /></label>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <button className="btn pri" disabled={busy} onClick={() => start("mic")}>ابدأ بالميكروفون</button>
          <button className="btn" disabled={busy} onClick={() => start("text")}>ابدأ بالكتابة أو اللصق</button>
        </div>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <select className="inp" style={{ maxWidth: 320 }} aria-label="تسجيل من مختبر الصوت" value={mediaId} onChange={(e) => setMediaId(e.target.value)}>
            <option value="">{recs.length ? "اختر تسجيلًا…" : "لا تسجيلات في مختبر الصوت بعد"}</option>
            {recs.map((r) => <option key={r.id} value={r.id}>{r.filename || `تسجيل ${r.id}`} · {fmtDateTimeAr(r.seen_at)}</option>)}
          </select>
          <button className="btn" disabled={busy || !mediaId} onClick={() => start("file")}>من تسجيل في مختبر الصوت</button>
          <Link className="mu" to="/audio-lab">ارفع التسجيل أو اجلبه برابط من «الصوت» أولًا</Link>
        </div>
        {err && <div className="msg err" role="alert">{err}</div>}
      </section>
      <section className="card side">
        <h2>الجلسات السابقة</h2>
        <LoadState l={l} what="الجلسات" />
        {l.data && !l.data.sessions.length && <span className="mu">لا جلسات بعد.</span>}
        {l.data?.sessions.map((s) => <div key={s.id} className="row"><Link className="f" to={`/live-session/${s.id}`}>{s.title}</Link>
          <span className="mu">{fmtDateTimeAr(s.created_at)}</span><span className={`pill ${s.status === "live" ? "p-ok" : "p-n"}`}>{s.status === "live" ? "جارية" : "انتهت"}</span></div>)}
      </section>
    </div>
  );
}

function LiveSessionView({ id }: { id: number }) {
  const nav = useNavigate();
  const l = useLoad(() => api<Sess>(`/api/live-sessions/${id}`), [id], { notFound: true });
  const [segs, setSegs] = useState<Seg[]>([]);
  const [text, setText] = useState("");
  const [msg, setMsg] = useState<{ k: string; t: string } | null>(null);
  const [rec, setRec] = useState(false);
  const [onlyWorthy, setOnlyWorthy] = useState(false);
  const mr = useRef<MediaRecorder | null>(null);
  const t0 = useRef(0);
  const [busy, run] = useSubmit();
  useEffect(() => { if (l.data) setSegs(l.data.segments); }, [l.data]);
  useEffect(() => () => { mr.current?.stop(); mr.current?.stream.getTracks().forEach((t) => t.stop()); }, []);
  const s = l.data;
  if (!s) return <LoadState l={l} what="الجلسة" />;
  const add = (rows: Seg[]) => setSegs((x) => [...x, ...rows]);

  const startMic = async () => {
    setMsg(null);
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") { setMsg({ k: "warn", t: "المتصفح لا يسمح بالتسجيل هنا. اكتب ما يُقال أو الصقه." }); return; }
    let stream: MediaStream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); } catch { setMsg({ k: "warn", t: "لم يُسمح بالميكروفون. اسمح به من المتصفح، أو اكتب ما يُقال." }); return; }
    t0.current = Date.now();
    // قطعة مستقلة كل 15 ثانية (مسجّل جديد لكل قطعة، فكل ملف صالح وحده)
    const loop = () => {
      const m = new MediaRecorder(stream);
      const startAt = (Date.now() - t0.current) / 1000;
      m.ondataavailable = async (e) => {
        if (!e.data.size) return;
        const fd = new FormData(); fd.append("file", e.data, "chunk.webm"); fd.append("offset", String(startAt));
        try {
          const r = await apiForm<{ available: boolean; reason: string; segments: Seg[] }>(`/api/live-sessions/${id}/chunk`, fd);
          if (!r.available) setMsg({ k: "warn", t: r.reason });
          add(r.segments);
        } catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
      };
      m.onstop = () => { if (mr.current === m && stream.active) loop(); };
      mr.current = m; m.start();
      setTimeout(() => { if (m.state === "recording") m.stop(); }, CHUNK_MS);
    };
    loop(); setRec(true);
  };
  const stopMic = () => { const m = mr.current; mr.current = null; m?.stop(); m?.stream.getTracks().forEach((t) => t.stop()); setRec(false); };
  const sendText = (e: React.FormEvent) => {
    e.preventDefault();
    run(async () => { try { const r = await api<{ segments: Seg[] }>(`/api/live-sessions/${id}/text`, { method: "POST", body: { text } }); add(r.segments); setText(""); } catch (x) { setMsg({ k: "err", t: (x as Error).message }); } });
  };
  const toClaim = (g: Seg) => run(async () => {
    try { const r = await api<{ claim_id: number }>(`/api/live-sessions/${id}/segments/${g.id}/claim`, { method: "POST", body: {} });
      setSegs((x) => x.map((y) => (y.id === g.id ? { ...y, claim_id: r.claim_id } : y))); setMsg({ k: "ok", t: `سُجّلت شائعة (#${r.claim_id}).` }); }
    catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  });
  const shown = onlyWorthy ? segs.filter((g) => g.worthy) : segs;
  const live = s.status === "live";
  return (
    <div className="cols">
      <section className="card grow" aria-labelledby="lv-h" data-live-session>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <h2 id="lv-h" style={{ flex: 1 }}>{s.title}</h2>
          <span className={`pill ${live ? "p-ok" : "p-n"}`}>{live ? (rec ? "يُسجَّل الآن" : "جارية") : "انتهت"}</span>
        </div>
        {!s.transcription.available && <div className="msg warn" role="status">{s.transcription.reason}</div>}
        {live && <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          {s.transcription.available && (rec ? <button className="btn" onClick={stopMic}>أوقف الميكروفون</button> : <button className="btn pri" onClick={startMic}>شغّل الميكروفون</button>)}
          <button className="btn" onClick={() => run(async () => { stopMic(); await api(`/api/live-sessions/${id}/end`, { method: "POST" }); l.reload(); })}>أنهِ الجلسة</button>
        </div>}
        {live && <form onSubmit={sendText} style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <textarea className="inp" style={{ flex: "1 1 300px" }} rows={2} value={text} onChange={(e) => setText(e.target.value)} placeholder="اكتب ما قيل أو الصق نصًا (تُقسَّم الجمل وحدها)" aria-label="نص يُضاف إلى الجلسة" />
          <button className="btn" disabled={busy || text.trim().length < 3}>أضف</button>
        </form>}
        {msg && <div className={`msg ${msg.k}`} role="status">{msg.t}</div>}
        <label className="chk"><input type="checkbox" checked={onlyWorthy} onChange={(e) => setOnlyWorthy(e.target.checked)} />الجمل التي تستحق التحقق فقط ({segs.filter((g) => g.worthy).length})</label>
        {!shown.length && <span className="mu">لا جمل بعد.</span>}
        {shown.map((g) => (
          <div key={g.id} className={`row${g.worthy ? " worthy" : ""}`} style={{ alignItems: "flex-start", flexWrap: "wrap" }} data-segment>
            <span className="mu" dir="ltr" style={{ minWidth: 64 }}>{g.at}</span>
            <span className="f"><span dir="auto" style={g.worthy ? { fontWeight: 600 } : undefined}>{g.text}</span>
              {g.worthy && <span className="mu" style={{ display: "block", fontSize: 12 }}>يستحق التحقق: {g.why}</span>}
              {g.worthy && <Estimate e={g.estimate} compact />}
              {(g.harm_reasons?.length ?? 0) > 0 && <span className="pill p-warn" data-harm style={{ fontSize: 12 }}>خطر محتمل: {g.harm_reasons!.join("، ")}</span>}</span>
            {g.claim_id ? <Link className="btn sm" to={`/claims/${g.claim_id}`}>الشائعة #{g.claim_id}</Link>
              : <button className={`btn sm${g.worthy ? " pri" : ""}`} disabled={busy} onClick={() => toClaim(g)}>سجّلها شائعة</button>}
          </div>
        ))}
      </section>
      <section className="card side">
        <h2>كيف تُرتَّب الجمل</h2>
        <span className="mu">قواعد ظاهرة: «فيه رقم»، «فيه نسبة»، «مقارنة»، «حكم مطلق»، «يذكر جهة رسمية»، «واقعة منسوبة»، «حدث يمكن تأكيده» (بالعامية أيضًا: «رح يقطعوا»). و«خطر محتمل» (صحة وعلاج، أطفال، مال وروابط، سلامة عامة، تحريض، ضغط للنشر) يُبرز الجملة حتى لو قلّت علامات الفحص. الإبراز يقول أين يوجد ما يُفحص أولًا، لا ما هو كاذب. التحية والرأي لا تُبرز.</span>
        <span className="mu">الصوت لا يُحفظ: كل قطعة تُفرَّغ ثم تُحذف. للتسجيل الكامل ارفعه في «الصوت».</span>
        <button className="btn sm" onClick={() => nav("/live-session")}>كل الجلسات</button>
      </section>
    </div>
  );
}
