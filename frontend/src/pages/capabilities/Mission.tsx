// «وضع المهمة»: ثلاث مهام متكررة على شاشة واحدة بخطوات مرقّمة: تحقق من رسالة أو منشور، تحقق من صورة، أرشف صفحة.
// رقم الشائعة في رابط الصفحة (?job=whatsapp&claim=42)، وكل خطوة تُبنى من الخادم: تكمل المهمة من أي تبويب أو جهاز (r2 P2-14).
// كل مهمة تنتهي بـ«انسخ الرد الجاهز للنشر» بعد الاعتماد. المراجعة الثنائية سارية: الحكم مسودة حتى يعتمده محرّر.
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, apiForm } from "../../api";
import { ReplyTemplates } from "../../components/ReplyTemplates";
import { SeenBefore, type PartnerMatch, type SeenMatch } from "../../components/SeenBefore";
import { useCan } from "../../session";
import { VERDICT_LABELS } from "../../lib/verdicts";
import { IntakeGuard, useIntakeCheck } from "../../components/IntakeGuard";

const LABELS = VERDICT_LABELS;
const GRADES = ["قاطع", "مؤشر قوي", "لا يكفي"];
const JOBS = [
  { k: "whatsapp", ar: "تحقق من رسالة أو منشور", short: "رسالة أو منشور" },
  { k: "image", ar: "تحقق من صورة", short: "صورة" },
  { k: "archive", ar: "أرشف صفحة", short: "حفظ صفحة" },
] as const;
type Job = (typeof JOBS)[number]["k"];
type VerdictRow = { label: string; evidence_grade: string; explanation: string; status: string };
type ClaimState = { id: number; status: string; has_approved: boolean; text?: string; evidence?: { grade: string; url: string; data?: { media_id?: number } }[];
  proposals?: VerdictRow[]; history?: VerdictRow[] };

/** رقم الشائعة في رابط الصفحة: يُقرأ عند الفتح، ويُكتب حين تُسجَّل الشائعة. */
function useClaimParam(): [number | null, (n: number | null) => void] {
  const [p, setP] = useSearchParams();
  const cid = Number(p.get("claim")) || null;
  const set = (n: number | null) => setP((prev) => {
    const q = new URLSearchParams(prev);
    if (n) q.set("claim", String(n)); else q.delete("claim");
    return q;
  }, { replace: true });
  return [cid, set];
}

/** آخر حكم على الشائعة كما في الخادم: المقترح المنتظر، وإلا المعتمد. */
export function serverVerdict(c: ClaimState | null): VerdictRow | null {
  if (!c) return null;
  const pend = c.proposals ?? [];
  if (pend.length) return pend[pend.length - 1];
  return [...(c.history ?? [])].reverse().find((v) => v.status === "approved") ?? null;
}

/** حالة المهمة محفوظة في هذا اللسان (sessionStorage): الرجوع من البطاقة أو المختبر يكمل من الخطوة نفسها لا من الأولى. */
export function useMissionState<T>(job: string, key: string, initial: T): [T, (v: T) => void] {
  const k = `marsad:mission:${job}:${key}`;
  const [v, setV] = useState<T>(() => {
    try { const raw = sessionStorage.getItem(k); return raw === null ? initial : (JSON.parse(raw) as T); } catch { return initial; }
  });
  const set = (x: T) => { setV(x); try { sessionStorage.setItem(k, JSON.stringify(x)); } catch { /* لسان خاص: لا حفظ */ } };
  return [v, set];
}
function clearMission(job: string) {
  try { Object.keys(sessionStorage).filter((k) => k.startsWith(`marsad:mission:${job}:`)).forEach((k) => sessionStorage.removeItem(k)); } catch { /* لا شيء */ }
}

export function Mission() {
  const [p, setP] = useSearchParams();
  const job = (JOBS.find((j) => j.k === p.get("job"))?.k ?? "whatsapp") as Job;
  const [round, setRound] = useState(0);
  const claimInUrl = !!p.get("claim");
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14, maxWidth: 860 }} data-mission={job}>
      <section className="card">
        <h2>وضع المهمة: {JOBS.find((j) => j.k === job)?.ar}</h2>
        <span className="mu">خطوات مرقّمة لمهمة واحدة حتى النهاية. ما تسجّله هنا يُحفظ في بطاقة الشائعة كالمعتاد.</span>
        <div className="seg" role="group" aria-label="المهمة">
          {JOBS.map((j) => <button key={j.k} className={job === j.k ? "on" : ""} aria-pressed={job === j.k} onClick={() => setP({ job: j.k })} title={j.ar}>{j.short}</button>)}
        </div>
        <div><button type="button" className="btn sm" onClick={() => { clearMission(job); setP({ job }); setRound(round + 1); }}>ابدأ مهمة جديدة</button>
          <span className="mu" style={{ fontSize: 12, marginInlineStart: 8 }}>{claimInUrl
            ? "رقم الشائعة في رابط هذه الصفحة: افتحه في تبويب آخر أو على جهاز آخر فتكمل من الخطوة نفسها."
            : "حين تسجّل الشائعة يُكتب رقمها في رابط الصفحة، فتكمل من حيث توقفت في أي تبويب أو جهاز."}</span></div>
      </section>
      {job === "whatsapp" && <WhatsAppFlow key={`wa${round}`} />}
      {job === "image" && <ImageFlow key={`img${round}`} />}
      {job === "archive" && <ArchiveFlow key={`ar${round}`} />}
    </div>
  );
}

function Step({ n, title, done, children, active }: { n: number; title: string; done?: boolean; active?: boolean; children: React.ReactNode }) {
  return (
    <section className={`card mission-step${done ? " done" : ""}`} aria-labelledby={`st-${n}`} data-inactive={active === false ? "1" : undefined} data-step={n}>
      <h3 id={`st-${n}`} style={{ margin: 0 }}><span className={`pill ${done ? "p-ok" : "p-ac"}`}>{done ? "✓" : n}</span> {title}</h3>
      {active !== false && children}
    </section>
  );
}

function useClaim(cid: number | null) {
  const [c, setC] = useState<ClaimState | null>(null);
  const load = () => { if (cid) api<ClaimState>(`/api/claims/${cid}`).then(setC).catch(() => {}); };
  useEffect(() => { load(); if (!cid) return; const t = setInterval(load, 15000); return () => clearInterval(t); }, [cid]); // eslint-disable-line react-hooks/exhaustive-deps
  return [c, load] as const;
}

function VerdictStep({ n, cid, onDone, job, conclusive = false, server = null }: { n: number; cid: number | null; onDone: () => void; job: string; conclusive?: boolean; server?: VerdictRow | null }) {
  const [f0, setF] = useMissionState(job, "verdict", { label: "مفبرك", evidence_grade: "مؤشر قوي", explanation: "" });
  const [msg, setMsg] = useState<{ k: string; t: string } | null>(null);
  const [sent0, setSent] = useMissionState(job, "sent", false);
  // ما في الخادم يتقدّم: حكم مقترح أو معتمد يظهر كما هو، لا القيم الافتراضية
  const sent = sent0 || !!server;
  const f = server ? { label: server.label, evidence_grade: server.evidence_grade, explanation: server.explanation } : f0;
  return (
    <Step n={n} title="اقترح الحكم وسببه في سطر" done={sent} active={!!cid}>
      {server && <span className="mu" data-verdict-from-server>{server.status === "approved" ? "الحكم المعتمد" : "الحكم المقترح"}: «{server.label}» · {server.evidence_grade}</span>}
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <label className="fld">الحكم<select className="inp" aria-label="الحكم" disabled={sent} value={f.label} onChange={(e) => setF({ ...f, label: e.target.value })}>{LABELS.map((x) => <option key={x}>{x}</option>)}</select></label>
        <label className="fld">درجة الدليل<select className="inp" aria-label="درجة الدليل" disabled={sent} value={f.evidence_grade} onChange={(e) => setF({ ...f, evidence_grade: e.target.value })}>
          {GRADES.map((x) => <option key={x} value={x} disabled={x === "قاطع" && !conclusive}>{x === "قاطع" && !conclusive ? "قاطع (يحتاج دليلًا قاطعًا له مصدر)" : x}</option>)}</select></label>
      </div>
      {!conclusive && <span className="mu" style={{ fontSize: 12 }}>«قاطع» يُتاح حين يكون الدليل في الخطوة السابقة «قاطع» وله رابط.</span>}
      <label className="fld">السبب في سطر واحد<input className="inp" value={f.explanation} disabled={sent} maxLength={280} placeholder="مثلًا: الصورة منشورة عام 2021 في بلد آخر" onChange={(e) => setF({ ...f, explanation: e.target.value })} /></label>
      <button className="btn pri" disabled={sent || f.explanation.trim().length < 10} onClick={async () => {
        try { await api(`/api/claims/${cid}/verdict`, { method: "POST", body: f }); setSent(true); setMsg({ k: "ok", t: "اقتُرح الحكم. يبقى مسودة حتى يعتمده محرّر." }); onDone(); }
        catch (e) { setMsg({ k: "err", t: (e as Error).message }); }
      }}>اقترح الحكم</button>
      {msg && <div className={`msg ${msg.k}`} role="status">{msg.t}</div>}
    </Step>
  );
}

/** نص الاعتماد حسب قاعدة الجهة: المراجعة الثنائية، أو الاعتماد الذاتي حين لا يوجد محرّر آخر. */
export function approvalNote(r: { four_eyes: boolean; approvers: number } | null): string {
  if (!r) return "الحكم مسودة حتى يُعتمد. الرد الجاهز يظهر هنا بعد الاعتماد.";
  if (r.four_eyes) return "الحكم مسودة حتى يعتمده محرّر غير كاتبه (المراجعة الثنائية). الرد الجاهز يظهر هنا بعد الاعتماد.";
  if (r.approvers <= 1) return "الحكم مسودة حتى يُعتمد. تعمل وحدك، فيمكنك اعتماده بنفسك ويُكتب عليه «اعتماد ذاتي». الرد الجاهز يظهر هنا بعد الاعتماد.";
  return "الحكم مسودة حتى يعتمده محرّر. الرد الجاهز يظهر هنا بعد الاعتماد.";
}

function ApprovalStep({ n, c, reload }: { n: number; c: ClaimState | null; reload: () => void }) {
  const can = useCan();
  const approved = !!c?.has_approved;
  const [rule, setRule] = useState<{ four_eyes: boolean; approvers: number } | null>(null);
  useEffect(() => { api<{ four_eyes: boolean; approvers: number }>("/api/workflow/people").then(setRule).catch(() => setRule(null)); }, []);
  return (
    <Step n={n} title="الاعتماد ثم الرد الجاهز" done={approved} active={!!c && c.status !== "new"}>
      {!approved && <>
        <div className="msg warn" role="status">{approvalNote(rule)}</div>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          {c && <Link className="btn" to={`/claims/${c.id}`}>افتح بطاقة الشائعة{can("verdicts.approve") ? " للاعتماد" : ""}</Link>}
          <button className="btn sm" onClick={reload}>تحقّق من الاعتماد</button>
        </div>
      </>}
      {approved && c && <><span className="mu">اعتُمد الحكم. انسخ الرد الجاهز للنشر (الحكم + سبب في سطر + الرابط):</span><ReplyTemplates cid={c.id} compact /></>}
    </Step>
  );
}

function ClaimStep({ n, text, setText, cid, setCid, placeholder }: { n: number; text: string; setText: (t: string) => void; cid: number | null; setCid: (n: number) => void; placeholder: string }) {
  const [seen, setSeen] = useState<(SeenMatch | PartnerMatch)[]>([]);
  const [err, setErr] = useState("");
  const [joined, setJoined] = useState("");
  const intake = useIntakeCheck(cid ? "" : text);
  const check = async () => {
    if (text.trim().length < 10) return;
    const fd = new FormData(); fd.append("text", text);
    try { setSeen((await apiForm<{ matches: (SeenMatch | PartnerMatch)[] }>("/api/labs/seen-before", fd)).matches); } catch { setSeen([]); }
  };
  return (
    <Step n={n} title="ما الذي يُتداول؟" done={!!cid}>
      <textarea className="inp" rows={4} value={text} disabled={!!cid} placeholder={placeholder} onChange={(e) => setText(e.target.value)} onBlur={check} aria-label="النص المتداول" />
      <SeenBefore matches={seen} />
      {/* قبل الحفظ في «وضع المهمة» أيضًا (E2، r2 P2-3): «تشبه شائعة موجودة» بثلاثة أزرار، أو «يبدو هذا نفيًا رسميًا» */}
      {!cid && <IntakeGuard text={text} check={intake} label="سجّلها شائعة" disabled={text.trim().length < 10}
        onCancel={() => setText("")} onText={setText} onCreated={(r) => { setErr(""); setJoined(r.joined ? r.message ?? "" : ""); setCid(r.id); }} />}
      {cid && <Link to={`/claims/${cid}`}>الشائعة #{cid}</Link>}
      {cid && joined && <div className="msg ok" role="status" data-mission-joined>{joined}</div>}
      {err && <div className="msg err" role="alert">{err}</div>}
    </Step>
  );
}

function WhatsAppFlow() {
  const [text, setText] = useMissionState("whatsapp", "text", "");
  const [urlCid, setUrlCid] = useClaimParam();
  const [cid0, setCid0] = useMissionState<number | null>("whatsapp", "cid", null);
  const cid = urlCid ?? cid0;
  const setCid = (n: number) => { setCid0(n); setUrlCid(n); };
  const [c, reload] = useClaim(cid);
  const [ev, setEv] = useMissionState("whatsapp", "ev", { title: "", url: "", grade: "مؤشر قوي" });
  const [evDone0, setEvDone] = useMissionState("whatsapp", "evDone", false);
  // الخطوات من الخادم: النص، وهل أُرفق دليل، وأعلى درجة له
  useEffect(() => { if (c?.text && !text) setText(c.text); }, [c?.text]); // eslint-disable-line react-hooks/exhaustive-deps
  const evDone = evDone0 || (c?.evidence?.length ?? 0) > 0;
  const conclusive = evDone && (ev.grade === "قاطع" || (c?.evidence ?? []).some((e) => e.grade === "قاطع" && !!e.url));
  const [err, setErr] = useState("");
  return (<>
    <ClaimStep n={1} text={text} setText={setText} cid={cid} setCid={setCid} placeholder="الصق رسالة واتساب كما وصلت (تُنظَّف «تمت إعادة توجيهه» والأرقام وحدها)" />
    <Step n={2} title="أضف دليلًا (مصدر رسمي أو تكذيب سابق)" done={evDone} active={!!cid}>
      <label className="fld">ما هو<input className="inp" value={ev.title} placeholder="بيان وزارة التربية على موقعها" onChange={(e) => setEv({ ...ev, title: e.target.value })} /></label>
      <label className="fld">الرابط<input className="inp" dir="ltr" value={ev.url} placeholder="https://" onChange={(e) => setEv({ ...ev, url: e.target.value, grade: !e.target.value.trim() && ev.grade === "قاطع" ? "مؤشر قوي" : ev.grade })} /></label>
      <label className="fld">درجة هذا الدليل<select className="inp" aria-label="درجة هذا الدليل" value={ev.grade} onChange={(e) => setEv({ ...ev, grade: e.target.value })}>
        {GRADES.map((x) => <option key={x} value={x} disabled={x === "قاطع" && !/^https?:\/\//.test(ev.url.trim())}>{x === "قاطع" && !/^https?:\/\//.test(ev.url.trim()) ? "قاطع (يحتاج الرابط)" : x}</option>)}</select></label>
      <button className="btn" disabled={evDone || !ev.title.trim()} onClick={async () => {
        try { await api(`/api/claims/${cid}/evidence`, { method: "POST", body: { kind: "link", ...ev } }); setEvDone(true); } catch (e) { setErr((e as Error).message); }
      }}>أضف الدليل</button>
      {err && <div className="msg err" role="alert">{err}</div>}
    </Step>
    <VerdictStep n={3} cid={evDone ? cid : null} onDone={reload} job="whatsapp" conclusive={conclusive} server={serverVerdict(c)} />
    <ApprovalStep n={4} c={c} reload={reload} />
  </>);
}

type Media = { id: number; seen_before?: SeenMatch[]; reverse?: { name: string; url: string }[]; overall?: { summary?: string; grade?: string } };

function ImageFlow() {
  const [text, setText] = useMissionState("image", "text", "");
  const [urlCid, setUrlCid] = useClaimParam();
  const [cid0, setCid0] = useMissionState<number | null>("image", "cid", null);
  const cid = urlCid ?? cid0;
  const setCid = (n: number) => { setCid0(n); setUrlCid(n); };
  const [c, reload] = useClaim(cid);
  const [m0, setM] = useMissionState<Media | null>("image", "media", null);
  useEffect(() => { if (c?.text && !text) setText(c.text); }, [c?.text]); // eslint-disable-line react-hooks/exhaustive-deps
  const mid = (c?.evidence ?? []).find((e) => e.data?.media_id)?.data?.media_id;
  const m = m0 ?? (mid ? { id: mid } : null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  return (<>
    <ClaimStep n={1} text={text} setText={setText} cid={cid} setCid={setCid} placeholder="ماذا يُقال عن الصورة؟ (مثلًا: صورة لفيضان في عمّان اليوم)" />
    <Step n={2} title="ارفع الصورة: هل رأيناها من قبل؟" done={!!m} active={!!cid}>
      <input type="file" accept="image/*" aria-label="الصورة" disabled={busy || !!m} onChange={async (e) => {
        const f = e.target.files?.[0]; if (!f) return;
        setBusy(true); setErr("");
        const fd = new FormData(); fd.append("file", f); fd.append("claim_id", String(cid));
        try { setM(await apiForm<Media>("/api/labs/media", fd)); } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
      }} />
      {busy && <span className="mu" role="status">يُفحص…</span>}
      {m && <>
        <SeenBefore matches={m.seen_before} />
        {!m.seen_before?.length && <span className="mu">لم نرَ هذه الصورة في شائعة سابقة. ابحث عنها عكسيًا:</span>}
        <Link className="btn sm" to={`/media-lab/${m.id}`}>افتح فحوصها والبحث العكسي</Link>
      </>}
      {err && <div className="msg err" role="alert">{err}</div>}
    </Step>
    <VerdictStep n={3} cid={m ? cid : null} onDone={reload} job="image" conclusive={m?.overall?.grade === "قاطع"} server={serverVerdict(c)} />
    <ApprovalStep n={4} c={c} reload={reload} />
  </>);
}

function ArchiveFlow() {
  const [url, setUrl] = useMissionState("archive", "url", "");
  const [claim, setClaim] = useMissionState("archive", "claim", "");
  const [s, setS] = useMissionState<{ id: number; url: string; sha256: string; status: string; title: string } | null>("archive", "snap", null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const cid = Number(claim) || null;
  const [c, reload] = useClaim(s && cid ? cid : null);
  const note = s ? `نسخة محفوظة من ${s.url}\nالبصمة (SHA-256): ${s.sha256}` : "";
  return (<>
    <Step n={1} title="الرابط الذي تريد حفظه قبل أن يُحذف" done={!!s}>
      <input className="inp" dir="ltr" value={url} disabled={!!s} placeholder="https://" onChange={(e) => setUrl(e.target.value)} aria-label="رابط الصفحة" />
      <label className="fld">رقم الشائعة التي تثبتها (اختياري)<input className="inp" inputMode="numeric" value={claim} disabled={!!s} onChange={(e) => setClaim(e.target.value.replace(/\D/g, ""))} /></label>
      <button className="btn pri" disabled={busy || !!s || !/^https?:\/\//.test(url)} onClick={async () => {
        setBusy(true); setErr("");
        try { setS(await api("/api/snapshots", { method: "POST", body: { url, claim_id: cid } })); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
      }}>{busy ? "تُحفظ…" : "احفظ الصفحة الآن"}</button>
      {err && <div className="msg err" role="alert">{err}</div>}
    </Step>
    <Step n={2} title="النسخة وبصمتها" done={!!s && s.status === "ok"} active={!!s}>
      {s && (s.status === "ok" ? <>
        <span>حُفظت «{s.title || s.url}». البصمة تثبت أن النسخة لم تتغير بعد حفظها.</span>
        <div className="share-text" dir="auto">{note}</div>
        <button className="btn sm" onClick={async () => { try { await navigator.clipboard.writeText(note); setCopied(true); } catch { setCopied(false); } }}>انسخ رابط الصفحة وبصمتها</button>
        {copied && <span className="msg ok" role="status">نُسخ.</span>}
        <Link className="btn sm" to="/tools/archive">كل الصفحات المحفوظة</Link>
      </> : <div className="msg err">تعذّر حفظ الصفحة. جرّب مرة أخرى أو احفظها يدويًا.</div>)}
    </Step>
    {cid && s && <ApprovalStep n={3} c={c} reload={reload} />}
  </>);
}
