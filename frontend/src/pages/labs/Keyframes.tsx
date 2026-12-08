// لقطات الفيديو المفتاحية: شبكة، ولكل لقطة «ابحث عن أصل الصورة» و«أرفقها دليلًا».
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { ClaimPicker, type PickedClaim } from "../../components/ClaimPicker";
import { localFileUrl, ReverseSearch } from "../../components/ReverseSearch";
import { countAr } from "../../lib/i18n";
import { mmssTenths } from "../../lib/visual";
import { useCan } from "../../session";
import type { Media } from "./common";
import "../../styles/visual.css";

export type Frame = { id: number; t: number; reason?: string; sha256?: string };

const FRAMES = { one: "لقطة", two: "لقطتان", few: "لقطات", many: "لقطة", zero: "لا لقطات" };

export function Keyframes({ m, onChange }: { m: Media; onChange: (m: Media) => void }) {
  const can = useCan();
  const kf = m.checks.find((c) => c.check === "keyframes");
  const frames: Frame[] = kf?.result.frames ?? [];
  const [every, setEvery] = useState(String(kf?.result.every ?? ""));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const redo = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr("");
    try { onChange(await api<Media>(`/api/labs/media/${m.id}/keyframes`, { method: "POST", body: { every: every ? Number(every) : null } })); }
    catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  };
  const stem = (m.filename || "فيديو").replace(/\.[^.]+$/, "");
  return (
    <section className="card" aria-label="اللقطات المفتاحية">
      <h2>لقطات من الفيديو للبحث عن أصله</h2>
      <span className="mu">
        {countAr(frames.length, FRAMES)} عند كل تغيّر في المشهد وعلى فواصل منتظمة. ابحث عن أصل أي لقطة في محركات البحث العامة:
        إن ظهرت منشورة قبل التاريخ المدّعى فالفيديو أقدم مما يُقال.
      </span>
      {frames.length > 0 && (
        <div className="kf-grid">
          {frames.map((f) => <FrameCard key={f.id} f={f} name={`لقطة - ${stem} عند ${mmssTenths(f.t).replace(":", "د")}ث`} canAttach={can("claims.create")} />)}
        </div>
      )}
      <form className="kf-tools" onSubmit={redo}>
        <label className="fld" style={{ width: 200 }} data-hint="لقطة كل كم ثانية، إضافة إلى لقطات تغيّر المشهد. الحد الأقصى 12 لقطة.">لقطة كل (ثانية)
          <input className="inp" type="number" min={0.5} max={3600} step={0.5} dir="ltr" value={every} onChange={(e) => setEvery(e.target.value)} aria-label="لقطة كل كم ثانية" placeholder="تلقائي" />
        </label>
        <button className="btn" disabled={busy}>{busy ? "يُستخرج…" : "استخرج اللقطات من جديد"}</button>
      </form>
      {err && <div className="msg err" role="alert">{err}</div>}
    </section>
  );
}

function FrameCard({ f, name, canAttach }: { f: Frame; name: string; canAttach: boolean }) {
  const [open, setOpen] = useState(false);
  const [claim, setClaim] = useState<PickedClaim | null>(null);
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<{ claim_id: number; already: boolean } | null>(null);
  const [err, setErr] = useState("");
  const attach = async () => {
    setBusy(true); setErr("");
    try { setRes(await api<{ claim_id: number; already: boolean }>(`/api/labs/keyframes/${f.id}/attach`, { method: "POST", body: { claim_id: claim!.id } })); }
    catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="kf" data-keyframe={f.id}>
      {f.sha256 && <img src={localFileUrl(f.sha256)} alt={`لقطة عند ${mmssTenths(f.t)}`} loading="lazy" />}
      <div className="hd"><b dir="ltr">{mmssTenths(f.t)}</b>{f.reason && <span className="mu">{f.reason}</span>}</div>
      {f.sha256 && <ReverseSearch sha={f.sha256} name={name} small />}
      {canAttach && (open ? (
        <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          <ClaimPicker value={claim} onChange={(c) => { setClaim(c); setRes(null); }} label="الادّعاء" />
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            <button type="button" className="btn sm pri" disabled={!claim || busy} onClick={attach}>{busy ? "يُرفق…" : "أرفق"}</button>
            <button type="button" className="btn sm" onClick={() => setOpen(false)}>إلغاء</button>
          </div>
          {res && <div className="msg ok" role="status">{res.already ? "اللقطة مرفقة بهذا الادّعاء من قبل." : "أُرفقت دليلًا."} <Link to={`/claims/${res.claim_id}`}>افتح البطاقة</Link></div>}
          {err && <div className="msg err" role="alert">{err}</div>}
        </div>
      ) : <button type="button" className="btn sm" onClick={() => setOpen(true)}>أرفقها دليلًا</button>)}
    </div>
  );
}
