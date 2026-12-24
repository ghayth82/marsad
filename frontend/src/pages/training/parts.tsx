// أجزاء مشتركة في التدريب: المادة كما انتشرت مع الأدلة المكشوفة وزر «اكشف دليلًا»، محرر نقاط التعليل للمدرّس،
// وخطوات «حقق بنفسك».
import { useState } from "react";
import { api } from "../../api";
import { countAr } from "../../lib/i18n";
import { useSubmit } from "../../ui/LoadState";

export type Material = { text?: string; url?: string; evidence?: string[] };
export type ExerciseView = { id: number; material: Material; evidence_total?: number; evidence_hidden?: number; hints?: number; hint_cost?: number;
  investigate?: { key: string; title: string; how: string }[]; lab?: { image_url?: string; lat?: number; lon?: number; when?: string } };

const EVIDENCE = { one: "دليل", two: "دليلان", few: "أدلة", many: "دليلًا", zero: "لا أدلة" };

/** المادة كما انتشرت، ثم ما كُشف من أدلة. hintUrl: يكشف الطالب الدليل التالي بنفسه (يكلّف نقاطًا). */
export function MaterialPanel({ e, hintUrl, hintBody, onHint, done, label = "مادة التمرين" }: { e: ExerciseView; hintUrl?: string; hintBody?: object;
  onHint?: (x: ExerciseView) => void; done?: boolean; label?: string }) {
  const [busy, guard] = useSubmit();
  const [err, setErr] = useState("");
  const ev = e.material.evidence ?? [];
  const hidden = e.evidence_hidden ?? 0;
  const hint = () => guard(async () => {
    setErr("");
    try { onHint?.(await api<ExerciseView>(hintUrl!, { method: "POST", body: hintBody ?? {} })); } catch (x) { setErr((x as Error).message); }
  });
  return (
    <>
      <h3 style={{ fontSize: 15, margin: "8px 0 4px" }}>المادة كما انتشرت</h3>
      <div className="card" style={{ background: "var(--sf2)", whiteSpace: "pre-wrap" }} aria-label={label}>{e.material.text}</div>
      {e.material.url && <a href={e.material.url} target="_blank" rel="noreferrer noopener">المادة الأصلية</a>}
      {(ev.length > 0 || hidden > 0) && (
        <>
          <h3 style={{ fontSize: 15, margin: "10px 0 4px" }}>ما وجده الفريق</h3>
          {ev.length > 0 ? <ol style={{ margin: 0, paddingInlineStart: 20 }} aria-label="الأدلة المكشوفة">{ev.map((x, i) => <li key={i}>{x}</li>)}</ol>
            : <span className="mu">لم يُكشف دليل بعد. حاول أن تحكم من المادة وحدها، أو اكشف دليلًا.</span>}
          {hidden > 0 && !done && hintUrl && (
            <div className="row" style={{ marginTop: 6 }}>
              <span className="f mu" style={{ fontSize: 14 }}>بقي {countAr(hidden, EVIDENCE)}. كل دليل تكشفه بنفسك قبل الإجابة يخصم {e.hint_cost ?? 5} نقاط{e.hints ? ` (كشفت ${countAr(e.hints, EVIDENCE)})` : ""}.</span>
              <button type="button" className="btn sm" disabled={busy} onClick={hint}>اكشف دليلًا</button>
            </div>
          )}
        </>
      )}
      {err && <div className="msg err" role="alert">{err}</div>}
    </>
  );
}

/** نقاط التعليل للمدرّس: عبارة يراها الطالب، وبدائلها تحت «بدائل» (الكلمات التي تُقبل). التخزين «العبارة|بديل|بديل». */
export function KeyPointsEditor({ value, onChange }: { value: string[]; onChange: (v: string[]) => void }) {
  const rows = value.length ? value : [""];
  const set = (i: number, label: string, alts: string) => {
    const next = [...rows];
    next[i] = [label.trim(), ...alts.split(/[،,\n]/).map((x) => x.trim()).filter(Boolean)].join("|");
    onChange(next.filter((x, k) => x.replace(/\|/g, "").trim() || k === i));
  };
  return (
    <fieldset className="card" style={{ background: "var(--sf2)" }}>
      <legend>النقاط الأساسية في التعليل</legend>
      <span className="mu" style={{ fontSize: 14 }}>اكتب كل نقطة كما تريد أن يراها الطالب. تحتها البدائل: كلمات أو عبارات تُقبل إن ذكر الطالب المعنى بها (افصل بينها بفاصلة).</span>
      {rows.map((kp, i) => {
        const [label, ...alts] = kp.split("|");
        return (
          <div key={i} style={{ display: "flex", flexDirection: "column", gap: 4, marginTop: 8 }}>
            <label className="fld">النقطة {i + 1}<input className="inp" value={label} onChange={(e) => set(i, e.target.value, alts.join("، "))} /></label>
            <details>
              <summary className="mu">بدائل ({alts.length})</summary>
              <textarea className="inp" rows={2} value={alts.join("، ")} onChange={(e) => set(i, label, e.target.value)} aria-label={`بدائل النقطة ${i + 1}`} />
            </details>
            <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} onClick={() => onChange(rows.filter((_x, k) => k !== i))}>احذف النقطة</button>
          </div>
        );
      })}
      <button type="button" className="btn sm" style={{ marginTop: 8 }} onClick={() => onChange([...rows, ""])}>أضف نقطة</button>
    </fieldset>
  );
}

export type Steps = Record<string, { finding: string; link?: string }>;

/** «حقق بنفسك»: كل خطوة بأداتها، ويكتب الطالب ما وجده فيها. */
export function InvestigatePanel({ e, steps, onChange, readOnly }: { e: ExerciseView; steps: Steps; onChange: (s: Steps) => void; readOnly?: boolean }) {
  const [exif, setExif] = useState("");
  const [sun, setSun] = useState({ when: e.lab?.when ?? "", ratio: "" });
  const [sunOut, setSunOut] = useState("");
  const [busy, guard] = useSubmit();
  if (!e.investigate?.length) return null;
  const img = e.lab?.image_url;
  const engines = img ? [
    ["Google Lens", `https://lens.google.com/uploadbyurl?url=${encodeURIComponent(img)}`],
    ["TinEye", `https://tineye.com/search?url=${encodeURIComponent(img)}`],
    ["Yandex", `https://yandex.com/images/search?rpt=imageview&url=${encodeURIComponent(img)}`],
  ] : [];
  const runSun = () => guard(async () => {
    try {
      const r = await api<{ sun: { shadow_per_meter?: number | null; daylight: boolean }; notes: string[]; consistent?: boolean }>("/api/classroom/tools/sun", { method: "POST",
        body: { lat: e.lab?.lat ?? 31.95, lon: e.lab?.lon ?? 35.93, when: sun.when, shadow_ratio: sun.ratio ? Number(sun.ratio) : null } });
      const exp = r.sun.shadow_per_meter ? `الظل المتوقع: ${r.sun.shadow_per_meter.toFixed(2)} من طول الجسم. ` : "";
      setSunOut(exp + (r.notes.length ? r.notes.join("؛ ") : r.consistent ? "الظل يتفق مع الوقت المدّعى." : ""));
    } catch (x) { setSunOut((x as Error).message); }
  });
  return (
    <section className="card" aria-labelledby="inv-h">
      <h2 id="inv-h">حقق بنفسك</h2>
      <span className="mu" style={{ fontSize: 14 }}>نفّذ كل خطوة بالأداة، واكتب ما وجدته بجملة واضحة (أربع كلمات على الأقل). تُصحَّح الخطوات مع إجابتك.</span>
      {e.investigate.map((s) => (
        <div key={s.key} style={{ marginTop: 10 }}>
          <b>{s.title}</b><br /><span className="mu" style={{ fontSize: 14 }}>{s.how}</span>
          <div className="row" style={{ flexWrap: "wrap", gap: 6 }}>
            {s.key === "reverse" && (engines.length ? engines.map(([n, u]) => <a key={n} className="btn sm" href={u} target="_blank" rel="noreferrer noopener">{n}</a>)
              : <span className="mu">لا صورة في هذا التمرين.</span>)}
            {s.key === "metadata" && <button type="button" className="btn sm" disabled={busy}
              onClick={() => guard(async () => setExif((await api<{ exif: string }>(`/api/classroom/exercises/${e.id}/lab/metadata`, { method: "POST" })).exif))}>افحص البيانات</button>}
            {s.key === "sun" && <>
              <input className="inp" style={{ width: 170 }} placeholder="2026-12-24 12:00" value={sun.when} onChange={(x) => setSun({ ...sun, when: x.target.value })} aria-label="الوقت المدّعى" />
              <input className="inp" style={{ width: 120 }} placeholder="طول الظل ÷ الطول" value={sun.ratio} onChange={(x) => setSun({ ...sun, ratio: x.target.value })} aria-label="نسبة الظل" />
              <button type="button" className="btn sm" disabled={busy || !sun.when} onClick={runSun}>احسب</button>
            </>}
          </div>
          {s.key === "metadata" && exif && <pre className="card" style={{ whiteSpace: "pre-wrap", background: "var(--sf2)" }}>{exif}</pre>}
          {s.key === "sun" && sunOut && <div className="msg">{sunOut}</div>}
          <label className="fld">ما وجدته
            <textarea className="inp" rows={2} disabled={readOnly} value={steps[s.key]?.finding ?? ""}
              onChange={(x) => onChange({ ...steps, [s.key]: { ...(steps[s.key] ?? {}), finding: x.target.value } })} /></label>
        </div>
      ))}
    </section>
  );
}
