import { Term } from "../../hints/HintLayer";
import { DateTimeField } from "../../ui/DateField";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, apiForm } from "../../api";
import { ClaimPicker, type PickedClaim } from "../../components/ClaimPicker";
import { DropZone, MEDIA_LIMITS } from "../../components/DropZone";
import { fmtDateTimeAr, sizeAr } from "../../lib/i18n";
import { type SeenMatch } from "../../components/SeenBefore";
import { Estimate, NoEstimate, type Est } from "../../components/Estimate";
import "../../styles/evidence.css";

export type Check = { id: number; check: string; label: string; grade: string; summary: string; result: Record<string, any>;
  estimate?: Est | null; no_estimate_why?: string };
export type Media = {
  id: number; kind: string; mime: string; filename: string; size: number; sha256: string; phash: string; width: number; height: number;
  duration: number; origin: string; url: string; seen_at: string; overall: { grade: string; because: { check: string; summary: string }[] };
  checks: Check[]; reverse_links: { name: string; url: string }[]; reused?: boolean; case_id?: number | null; confidential_seen?: string;
  seen_before?: SeenMatch[]; found_earlier?: { url: string; date: string; engine: string; note: string }[];
};
/** الأدوات الاختيارية كما يراها الصحفي (يفعّلها المدير). */
export type LabTools = { ytdlp: boolean; ytdlp_installed: boolean; tsa: boolean; detectors: { id: string; name: string; has_key: boolean }[]; mode: string };
let toolsCache: Promise<LabTools> | null = null;
export const labTools = () => (toolsCache ??= api<LabTools>("/api/labs/tools").catch(() => ({ ytdlp: false, ytdlp_installed: false, tsa: false, detectors: [], mode: "desktop" })));
/** الفحوص الفنية (خلف «تفاصيل فنية»): شهادة المصدر، خريطة مواضع التعديل، البيانات الوصفية، البصمات. */
export const TECH = new Set(["c2pa", "ela", "exif", "hashes", "probe"]);
export type Recent = { id: number; kind: string; filename: string; seen_at: string; grade: string };
export type Attached = { evidence_id: number; grade: string; grade_text: string; summary: string; media_id: number; already: boolean;
  date_check: { older: boolean; days: number; text: string } | null; gps: { lat: number; lon: number } | null;
  seen_before?: import("../../components/SeenBefore").SeenMatch[] };

export const gradePill = (g: string) => (g === "قاطع" ? "p-ok" : g === "مؤشر قوي" ? "p-warn" : g === "مؤشر" ? "p-ac" : "p-n");
export const gradeText = (g: string) => (g === "لا يكفي" ? "لا يكفي للحكم" : g === "قاطع" ? "دليل قاطع" : g === "مؤشر" ? "مؤشر (لا يكفي وحده للحكم)" : g);
export const fileUrl = (rel: string) => `/api/labs/files/${rel.split("/").pop()!.split(".")[0]}`;
export const fmt = (s: string) => fmtDateTimeAr(s);
export const mmss = (t: number) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
export const mapUrl = (g: { lat: number; lon: number }) => `https://www.openstreetmap.org/?mlat=${g.lat}&mlon=${g.lon}#map=16/${g.lat}/${g.lon}`;
/** مسار الملف في مختبره؛ من دليل في ادّعاء يُضاف ?claim= فيُختار الادّعاء نفسه عند «أرفق بالادّعاء». */
export const labPath = (m: { kind: string; id: number }, claimId?: number) =>
  `/${m.kind === "audio" ? "audio-lab" : "media-lab"}/${m.id}${claimId ? `?claim=${claimId}` : ""}`;

/** يملأ «اختر الادّعاء» بالادّعاء الذي فُتح المختبر منه (?claim=). */
export function useClaimPrefill(claimId: number | undefined, set: (c: PickedClaim) => void) {
  useEffect(() => {
    if (!claimId) return;
    let live = true;
    api<{ id: number; text: string }>(`/api/claims/${claimId}`).then((c) => { if (live) set({ id: c.id, text: c.text }); }).catch(() => {});
    return () => { live = false; };
  }, [claimId]); // eslint-disable-line react-hooks/exhaustive-deps
}
const sizeMb = (b: number) => sizeAr(b); // أسلوب واحد للأحجام في كل الشاشات

/** نموذج الرفع: اسحب الملف أو الصقه أو اختره (يبدأ الفحص فورًا)، أو ضع رابطًا، مع التاريخ المدّعى (يُقارن به الأرشيف). */
export function UploadForm({ accept, onDone, label, sample, claimId, caseId }: { accept: string; onDone: (m: Media) => void; label: string; sample?: boolean; claimId?: number;
  caseId?: number }) {
  const [file, setFile] = useState<File | null>(null);
  const [url, setUrl] = useState("");
  const [claimed, setClaimed] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [tools, setTools] = useState<LabTools | null>(null);
  useEffect(() => { labTools().then(setTools); }, []);
  const send = async (f: File | null) => {
    setErr(""); setBusy(true);
    const fd = new FormData();
    if (f) fd.append("file", f); else fd.append("url", url.trim());
    if (claimed) fd.append("claimed_at", new Date(claimed).toISOString());
    if (claimId) fd.append("claim_id", String(claimId));
    if (caseId) fd.append("case_id", String(caseId));  // مادة لتحقيق سري: لفريقه وحده
    try { onDone(await apiForm<Media>("/api/labs/media", fd)); setFile(null); setUrl(""); }
    catch (x) { setErr((x as Error).message); }
    finally { setBusy(false); }
  };
  const submit = (e?: React.FormEvent) => { e?.preventDefault(); void send(file); };
  const fetchPost = async () => {
    setErr(""); setBusy(true);
    try { onDone(await api<Media>("/api/labs/media/fetch", { method: "POST", body: { url: url.trim(), ...(claimId ? { claim_id: claimId } : {}) } })); setUrl(""); }
    catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  };
  const isPost = /^https?:\/\/([a-z0-9-]+\.)*(youtube\.com|youtu\.be|x\.com|twitter\.com|tiktok\.com|facebook\.com|fb\.watch|instagram\.com|t\.me|vimeo\.com)\//i.test(url.trim());
  const server = tools?.mode === "server";
  const audio = accept.startsWith("audio");  // مختبر الصوت: كلمات التسجيل لا الصورة
  return (
    <form className="card" onSubmit={submit} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      <h2>{label}</h2>
      <DropZone accept={accept} busy={busy} pasteAnywhere limits={MEDIA_LIMITS} sizeCheck="lab" title={audio ? "اسحب التسجيل الصوتي إلى هنا" : "اسحب الصورة أو الفيديو أو التسجيل إلى هنا"}
                chosen={file ? `${file.name} · ${sizeMb(file.size)}` : undefined}
                onFiles={(fs) => { setFile(fs[0]); setUrl(""); void send(fs[0]); }} />
      {busy && file && <span className="mu" role="status">يجري فحص «{file.name}»…</span>}
      <label className="fld">أو رابط مباشر للملف<input className="inp" dir="ltr" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://…" aria-label="رابط الملف" /></label>
      {isPost && tools?.ytdlp && tools.ytdlp_installed && (
        <div className="row" style={{ flexWrap: "wrap", gap: 8 }}>
          <button type="button" className="btn" disabled={busy} onClick={fetchPost}>{busy ? "يُجلب الفيديو…" : "اجلب الفيديو من الرابط"}</button>
          <span className="mu" style={{ fontSize: 12, flex: "1 1 240px" }}>للتحقق الصحفي فقط: شروط بعض المنصات تقيّد تنزيل المحتوى. الحد 200 ميغابايت و4 دقائق، ويُحفظ في أرشيف المرصد.</span>
        </div>
      )}
      {isPost && !tools?.ytdlp && <span className="mu" style={{ fontSize: 12 }}>هذا رابط منشور لا رابط ملف. نزّل الفيديو على جهازك ثم ارفعه (أو يفعّل المدير «جلب الفيديو من المنصات»).</span>}
      <DateTimeField label="التاريخ المدّعى (اختياري)" value={claimed} onChange={setClaimed} hint={audio ? "متى يُقال إن التسجيل سُجّل؟ اتركه فارغًا إن لم تعرف." : "متى يُقال إن الصورة التُقطت؟ اتركه فارغًا إن لم تعرف."} />
      {err && <div className="msg err" role="alert">{err}</div>}
      <button className="btn pri" disabled={busy || (!file && !url.trim())}>{busy ? "يجري الفحص…" : file ? "افحص الملف المختار" : "افحص"}</button>
      {sample && <button type="button" className="btn" disabled={busy} onClick={async () => {
        setErr(""); setBusy(true);
        try { onDone(await api<Media>("/api/labs/media/sample", { method: "POST" })); } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
      }}>جرّب بمثال</button>}
      <span className="mu" style={{ fontSize: 12 }}>
        {server ? <>يُحفظ الملف في <Term k="الأرشيف">أرشيف المرصد</Term> مع <Term k="البصمة">بصمته</Term>، ولا يُرسل إلى أي جهة خارجية.</>
          : <>يُحفظ الملف على جهازك في <Term k="الأرشيف" /> مع <Term k="البصمة">بصمته</Term>، ولا يُرسل إلى أي جهة خارجية.</>}
        {" "}الملف نفسه إن رُفع مرة ثانية تُعرض نتيجته السابقة.</span>
    </form>
  );
}

/** الفحوص: كل فحص بجملته مرة واحدة. الفنية (شهادة المصدر، خريطة مواضع التعديل، البيانات الوصفية) خلف «تفاصيل فنية». */
export function Checks({ m }: { m: Media }) {
  const shown = m.checks.filter((c) => c.check !== "hashes" && !(c.check === "ocr" && !hasText(c.result.text)));
  const plain = shown.filter((c) => !TECH.has(c.check));
  const tech = shown.filter((c) => TECH.has(c.check));
  const row = (c: Check) => (
    <div key={c.id} className="row" data-check={c.check}>
      <span className="f"><b>{c.label}</b><br /><span className="mu">{c.summary}</span>
        <Estimate e={c.estimate} compact /><NoEstimate why={c.no_estimate_why} /></span>
      {c.grade && c.grade !== "—" && <span className={`pill ${gradePill(c.grade)}`}>{c.grade === "مؤشر" ? "مؤشر" : gradeText(c.grade)}</span>}
    </div>
  );
  return (
    <section className="card">
      <h2>الفحوص</h2>
      {plain.map(row)}
      {tech.length > 0 && (
        <details data-tech-checks className="tech">
          <summary className="mu" style={{ cursor: "pointer" }}>تفاصيل فنية ({tech.length})</summary>
          {tech.map(row)}
        </details>
      )}
    </section>
  );
}

/** نص OCR حقيقي، لا «=» ولا رموز متناثرة. */
export const hasText = (t: unknown) => typeof t === "string" && (t.match(/[\p{L}\p{N}]/gu)?.length ?? 0) >= 2;

export function Verdict({ m, attach: withAttach = true, claimId }: { m: Media; attach?: boolean; claimId?: number }) {
  const [claim, setClaim] = useState<PickedClaim | null>(null);
  useClaimPrefill(claimId, setClaim);
  const [res, setRes] = useState<(Attached & { cid: number }) | null>(null);
  const [err, setErr] = useState("");
  const attach = async () => {
    setErr(""); setRes(null);
    try { const r = await api<Attached>(`/api/labs/media/${m.id}/attach`, { method: "POST", body: { claim_id: claim!.id } }); setRes({ ...r, cid: claim!.id }); }
    catch (x) { setErr((x as Error).message); }
  };
  return (
    <section className="card" aria-label="النتيجة">
      <h2>النتيجة بدرجات الدليل</h2>
      <span className={`pill ${gradePill(m.overall.grade)}`} style={{ fontSize: 15, height: 30, alignSelf: "flex-start" }}>{gradeText(m.overall.grade)}</span>
      {m.overall.because.length > 0 && <span className="mu">بناءً على: {m.overall.because.map((b) => m.checks.find((c) => c.check === b.check)?.label ?? b.check).join("، ")} (التفاصيل في «الفحوص»)</span>}
      <p className="mu" style={{ fontSize: 12 }}>لا تُصدر الأداة حكمًا قاطعًا دون دليل قاطع.{m.kind === "audio" ? "" : " خريطة مواضع التعديل والبيانات الوصفية مؤشرات فقط."}</p>
      {withAttach && <ClaimPicker value={claim} onChange={(c) => { setClaim(c); setRes(null); }} label="أرفق النتيجة دليلًا في شائعة" />}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        {withAttach && <button className="btn" disabled={!claim} onClick={attach}>أرفق بالشائعة</button>}
        <a className="btn" href={`/api/labs/media/${m.id}/report`} target="_blank" rel="noreferrer">تقرير التحقق</a>
      </div>
      {res && (
        <div className="msg ok" role="status">
          {res.already ? `الملف مرفق بالشائعة #${res.cid} من قبل، بدرجة «${res.grade_text}».` : `أُرفق بالشائعة #${res.cid} بدرجة «${res.grade_text}».`}{" "}
          <Link to={`/claims/${res.cid}`}>افتح بطاقة الشائعة</Link>
          {res.date_check && <div className={res.date_check.older ? "msg warn" : "mu"} style={{ marginTop: 6 }}>{res.date_check.text}</div>}
        </div>
      )}
      {err && <div className="msg err" role="alert">{err}</div>}
    </section>
  );
}
