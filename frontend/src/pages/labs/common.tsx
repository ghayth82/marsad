import { Term } from "../../hints/HintLayer";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, apiForm } from "../../api";
import { ClaimPicker, type PickedClaim } from "../../components/ClaimPicker";
import { DropZone, MEDIA_LIMITS } from "../../components/DropZone";
import { fmtDateTimeAr } from "../../lib/i18n";
import "../../styles/evidence.css";

export type Check = { id: number; check: string; label: string; grade: string; summary: string; result: Record<string, any> };
export type Media = {
  id: number; kind: string; mime: string; filename: string; size: number; sha256: string; phash: string; width: number; height: number;
  duration: number; origin: string; url: string; seen_at: string; overall: { grade: string; because: { check: string; summary: string }[] };
  checks: Check[]; reverse_links: { name: string; url: string }[]; reused?: boolean;
};
export type Recent = { id: number; kind: string; filename: string; seen_at: string; grade: string };
export type Attached = { evidence_id: number; grade: string; grade_text: string; summary: string; media_id: number; already: boolean;
  date_check: { older: boolean; days: number; text: string } | null; gps: { lat: number; lon: number } | null };

export const gradePill = (g: string) => (g === "قاطع" ? "p-ok" : g === "مؤشر قوي" ? "p-warn" : g === "مؤشر" ? "p-ac" : "p-n");
export const gradeText = (g: string) => (g === "لا يكفي" ? "لا يكفي للحكم" : g === "قاطع" ? "دليل قاطع" : g === "مؤشر" ? "مؤشر (لا يكفي وحده للحكم)" : g);
export const fileUrl = (rel: string) => `/api/labs/files/${rel.split("/").pop()!.split(".")[0]}`;
export const fmt = (s: string) => fmtDateTimeAr(s);
export const mmss = (t: number) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
export const mapUrl = (g: { lat: number; lon: number }) => `https://www.openstreetmap.org/?mlat=${g.lat}&mlon=${g.lon}#map=16/${g.lat}/${g.lon}`;
export const labPath = (m: { kind: string; id: number }) => `/${m.kind === "audio" ? "audio-lab" : "media-lab"}/${m.id}`;
const sizeMb = (b: number) => `${(b / 1048576).toFixed(b < 10485760 ? 1 : 0)} ميغابايت`;

/** نموذج الرفع: اسحب الملف أو الصقه أو اختره، أو ضع رابطًا، مع التاريخ المدّعى (يُقارن به الأرشيف). */
export function UploadForm({ accept, onDone, label, sample }: { accept: string; onDone: (m: Media) => void; label: string; sample?: boolean }) {
  const [file, setFile] = useState<File | null>(null);
  const [url, setUrl] = useState("");
  const [claimed, setClaimed] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const submit = async (e?: React.FormEvent) => {
    e?.preventDefault(); setErr(""); setBusy(true);
    const f = new FormData();
    if (file) f.append("file", file); else f.append("url", url.trim());
    if (claimed) f.append("claimed_at", new Date(claimed).toISOString());
    try { onDone(await apiForm<Media>("/api/labs/media", f)); setFile(null); setUrl(""); }
    catch (x) { setErr((x as Error).message); }
    finally { setBusy(false); }
  };
  return (
    <form className="card" onSubmit={submit} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      <h2>{label}</h2>
      <DropZone accept={accept} busy={busy} pasteAnywhere limits={MEDIA_LIMITS} sizeCheck="lab" title="اسحب الصورة أو الفيديو أو التسجيل إلى هنا"
                chosen={file ? `${file.name} · ${sizeMb(file.size)}` : undefined} onFiles={(fs) => { setFile(fs[0]); setUrl(""); }} />
      <label className="fld">أو رابط مباشر للملف<input className="inp" dir="ltr" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://…" aria-label="رابط الملف" /></label>
      <label className="fld">التاريخ المدّعى (اختياري)<input className="inp" type="datetime-local" value={claimed} onChange={(e) => setClaimed(e.target.value)} aria-label="التاريخ المدّعى" />
        <span className="mu" style={{ fontWeight: 400 }}>متى يُقال إن الصورة التُقطت؟ اتركه فارغًا إن لم تعرف.</span></label>
      {err && <div className="msg err" role="alert">{err}</div>}
      <button className="btn pri" disabled={busy || (!file && !url.trim())}>{busy ? "يجري الفحص…" : "افحص"}</button>
      {sample && <button type="button" className="btn" disabled={busy} onClick={async () => {
        setErr(""); setBusy(true);
        try { onDone(await api<Media>("/api/labs/media/sample", { method: "POST" })); } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
      }}>جرّب بمثال</button>}
      <span className="mu" style={{ fontSize: 12 }}>يُحفظ الملف على جهازك في <Term k="الأرشيف" /> مع <Term k="البصمة">بصمته</Term>، ولا يُرسل إلى أي جهة خارجية. الملف نفسه إن رُفع مرة ثانية تُعرض نتيجته السابقة.</span>
    </form>
  );
}

export function Checks({ m }: { m: Media }) {
  const shown = m.checks.filter((c) => c.check !== "hashes" && !(c.check === "ocr" && !hasText(c.result.text)));
  return (
    <section className="card">
      <h2>الفحوص</h2>
      {shown.map((c) => (
        <div key={c.id} className="row" data-check={c.check}>
          <span className="f"><b>{c.label}</b><br /><span className="mu">{c.summary}</span></span>
          {c.grade && c.grade !== "—" && <span className={`pill ${gradePill(c.grade)}`}>{c.grade === "مؤشر" ? "مؤشر" : gradeText(c.grade)}</span>}
        </div>
      ))}
    </section>
  );
}

/** نص OCR حقيقي، لا «=» ولا رموز متناثرة. */
export const hasText = (t: unknown) => typeof t === "string" && (t.match(/[\p{L}\p{N}]/gu)?.length ?? 0) >= 2;

export function Verdict({ m }: { m: Media }) {
  const [claim, setClaim] = useState<PickedClaim | null>(null);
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
      {m.overall.because.map((b) => <p key={b.check} style={{ margin: "8px 0 0" }}>{b.summary}</p>)}
      <p className="mu" style={{ fontSize: 12 }}>لا تُصدر الأداة حكمًا قاطعًا دون دليل قاطع.{m.kind === "audio" ? "" : " تحليل الضغط والبيانات الوصفية مؤشرات فقط."}</p>
      <ClaimPicker value={claim} onChange={(c) => { setClaim(c); setRes(null); }} label="أرفق النتيجة دليلًا في ادّعاء" />
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <button className="btn" disabled={!claim} onClick={attach}>أرفق بالادّعاء</button>
        <a className="btn" href={`/api/labs/media/${m.id}/report`} target="_blank" rel="noreferrer">تقرير التحقق</a>
      </div>
      {res && (
        <div className="msg ok" role="status">
          {res.already ? `الملف مرفق بالادّعاء #${res.cid} من قبل، بدرجة «${res.grade_text}».` : `أُرفق بالادّعاء #${res.cid} بدرجة «${res.grade_text}».`}{" "}
          <Link to={`/claims/${res.cid}`}>افتح بطاقة الادّعاء</Link>
          {res.date_check && <div className={res.date_check.older ? "msg warn" : "mu"} style={{ marginTop: 6 }}>{res.date_check.text}</div>}
        </div>
      )}
      {err && <div className="msg err" role="alert">{err}</div>}
    </section>
  );
}
