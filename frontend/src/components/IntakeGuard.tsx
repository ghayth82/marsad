// قبل حفظ شائعة من أي مدخل (قرار غيث E2 وE3، 26/12): تنبيه «تشبه شائعة موجودة» بصاحبها وحالتها وثلاثة أزرار
// («ضمّها الآن» / «سجّلها مستقلة» / «ألغِ»)، وتعرّف النفي الرسمي الملصوق («أضفه دليلًا للشائعة #N»، أو سجّل ما يُتداول
// والنفي دليلًا معه). يُستعمل في «الشائعات» و«ابدأ بما لديك» و«وضع المهمة» و«تحقق من هذا الخبر».
import { Estimate, type Est } from "./Estimate";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";

export type SimilarRow = { id: number; text: string; status: string; status_ar: string; owner: string; owner_role: string;
  verdict: string | null; verdict_status: string | null; verdict_grade: string | null; link: string; score: number; differs_ar?: string; versions?: number; estimate?: Est | null };
export type Denial = { body: string; circulating: string; word: string };
export type IntakeCheck = { similar: SimilarRow[]; denial: Denial | null; denial_matches?: SimilarRow[] };
export type Created = { id: number; joined?: boolean; existing?: boolean; message?: string };

/** فحص النص قبل الحفظ (بعد توقف الكتابة 400 م.ث): الشبيهة بصاحبها وحالتها، وهل هو نفي رسمي. */
export function useIntakeCheck(text: string, delay = 400): IntakeCheck | null {
  const [r, setR] = useState<{ text: string; c: IntakeCheck } | null>(null);
  useEffect(() => {
    if (text.trim().length < 10) { setR(null); return; }
    const t = setTimeout(() => api<IntakeCheck>("/api/claims/intake-check", { method: "POST", body: { text: text.slice(0, 20000) } })
      .then((c) => setR({ text, c })).catch(() => {}), delay);
    return () => clearTimeout(t);
  }, [text, delay]);
  return r && r.text === text ? r.c : null;
}

/** الشبيهة حقًا (لا «شبيهة لكن تختلف في الرقم/المحافظة»). */
export const sameRows = (c: IntakeCheck | null) => (c?.similar ?? []).filter((s) => !s.differs_ar);

export function verdictLine(s: SimilarRow): string {
  if (!s.verdict) return "";
  return s.verdict_status === "approved" ? `الحكم: ${s.verdict}` : `حكم مقترح لم يُعتمد بعد: ${s.verdict}`;
}

/** بطاقة «تشبه شائعة موجودة» قبل الحفظ. */
export function SimilarWarning({ row, busy, onJoin, onIndependent, onCancel }: {
  row: SimilarRow; busy?: boolean; onJoin: () => void; onIndependent: () => void; onCancel: () => void;
}) {
  return (
    <div className="msg warn similar-warn" role="alert" data-similar-warning>
      <b>تشبه شائعة موجودة: #{row.id}</b>
      <span dir="auto">«{row.text}»</span>
      <Estimate e={row.estimate} compact />
      <span className="mu">
        {row.status_ar}{row.owner ? ` · ${row.owner_role} ${row.owner}` : ""}{verdictLine(row) ? ` · ${verdictLine(row)}` : ""}
        {" · "}<Link to={row.link}>افتحها</Link>
      </span>
      <div className="smart-actions">
        <button type="button" className="btn sm pri" disabled={busy} onClick={onJoin} data-join-now
          title="لا تُسجَّل شائعة جديدة: يُضاف النص (ورابطه) رواية أخرى للشائعة الموجودة">ضمّها الآن</button>
        <button type="button" className="btn sm" disabled={busy} onClick={onIndependent} data-register-independent
          title={`تُحفظ شائعة جديدة بعلامة «تشبه #${row.id}» فيدمجها المحرّر لاحقًا إن رأى ذلك`}>سجّلها مستقلة</button>
        <button type="button" className="btn sm" disabled={busy} onClick={onCancel} data-intake-cancel>ألغِ</button>
      </div>
    </div>
  );
}

/** «يبدو هذا نفيًا رسميًا»: ما يُتداول هو الشائعة، والنفي دليل لها. */
export function DenialNotice({ d, matches, busy, onUseCirculating, onAddEvidence }: {
  d: Denial; matches: SimilarRow[]; busy?: boolean; onUseCirculating: (circulating: string) => void; onAddEvidence: (id: number) => void;
}) {
  const [circ, setCirc] = useState(d.circulating);
  useEffect(() => setCirc(d.circulating), [d.circulating]);
  const m = matches.find((x) => !x.differs_ar);
  return (
    <div className="msg warn" role="status" data-denial-notice>
      <b>يبدو هذا نفيًا رسميًا من {d.body}. ما الذي يُتداول؟</b>
      <span className="mu">نتحقق من الشائعة نفسها لا من النفي. النفي يُحفظ دليلًا «بيان رسمي» معها، وتختار درجته كما تراها.</span>
      {m && <div className="smart-actions">
        <button type="button" className="btn sm pri" disabled={busy} onClick={() => onAddEvidence(m.id)} data-denial-evidence>
          أضفه دليلًا للشائعة #{m.id}</button>
        <span className="mu" dir="auto">«{m.text.slice(0, 120)}» · {m.status_ar}</span>
      </div>}
      <label className="fld">ما يُتداول (يُحفظ نصًا للشائعة)
        <textarea className="inp" rows={2} style={{ height: "auto" }} value={circ} onChange={(e) => setCirc(e.target.value)} aria-label="ما يُتداول" />
      </label>
      <div className="smart-actions">
        <button type="button" className={`btn sm${m ? "" : " pri"}`} disabled={busy || circ.trim().length < 10} onClick={() => onUseCirculating(circ.trim())}
          data-denial-use>سجّل ما يُتداول شائعة، والنفي دليلًا معها</button>
      </div>
    </div>
  );
}

type Body = { text: string; item_id?: number; original?: string; tags?: string[] };

/** الحفظ بقرار الصحفي: on_similar = "" (لا شبيهة) | "independent" | "join". */
export function createClaim(body: Body, choice: "" | "independent" | "join" = "", similarId?: number, denial?: { text: string; body: string }): Promise<Created> {
  return api<Created>("/api/claims", { method: "POST", body: {
    ...body, ...(choice ? { on_similar: choice, similar_id: similarId } : {}),
    ...(denial ? { denial_text: denial.text, denial_body: denial.body } : {}),
  } });
}

/** زر الحفظ مع التنبيهين: يُظهر بطاقة الشبيهة أو النفي بدل الحفظ المباشر، ولا يُحفظ شيء حتى يختار الصحفي. */
export function IntakeGuard({ text, body, check, label = "تسجيل وفتح البطاقة", disabled, onCreated, onCancel, onText }: {
  text: string; body?: Omit<Body, "text">; check: IntakeCheck | null; label?: string; disabled?: boolean;
  onCreated: (c: Created) => void; onCancel?: () => void; onText?: (t: string) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [dismissed, setDismissed] = useState<string>("");  // «ألغِ» يُخفي البطاقة لهذا النص فقط
  const same = sameRows(check);
  const run = async (f: () => Promise<Created>) => {
    setBusy(true); setErr("");
    try { onCreated(await f()); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const showDenial = check?.denial && dismissed !== text;
  const showSimilar = !showDenial && same.length > 0 && dismissed !== text;
  return (
    <>
      {showDenial && check?.denial && <DenialNotice d={check.denial} matches={check.denial_matches ?? []} busy={busy}
        onAddEvidence={(id) => run(async () => {
          await api(`/api/claims/${id}/denial-evidence`, { method: "POST", body: { text, body: check.denial!.body } });
          return { id, joined: true, message: `أُضيف النفي دليلًا «بيان رسمي» للشائعة #${id}؛ لم تُسجَّل شائعة جديدة.` };
        })}
        onUseCirculating={(c) => { if (onText) onText(c); run(() => createClaim({ ...body, text: c }, "", undefined, { text, body: check.denial!.body })); }} />}
      {showDenial && <button type="button" className="btn sm" disabled={busy} onClick={() => setDismissed(text)} data-denial-ignore>ليس نفيًا: سجّل النص كما هو</button>}
      {showSimilar && <SimilarWarning row={same[0]} busy={busy}
        onJoin={() => run(() => createClaim({ ...body, text }, "join", same[0].id))}
        onIndependent={() => run(() => createClaim({ ...body, text }, "independent", same[0].id))}
        onCancel={() => { setDismissed(text); onCancel?.(); }} />}
      {err && <div className="msg err" role="alert">{err}</div>}
      {!showDenial && !showSimilar && <button type="button" className="btn pri" disabled={disabled || busy}
        onClick={() => run(() => createClaim({ ...body, text }, ""))} data-intake-save>{busy ? "يُسجَّل…" : label}</button>}
    </>
  );
}

/** فحص فوري لمدخل لا يكتب فيه الصحفي (خبر مرصود): يعيد الشبيهة الأولى أو null. */
export async function firstSimilar(text: string): Promise<{ row: SimilarRow | null; check: IntakeCheck | null }> {
  try {
    const c = await api<IntakeCheck>("/api/claims/intake-check", { method: "POST", body: { text: text.slice(0, 20000) } });
    return { row: sameRows(c)[0] ?? null, check: c };
  } catch { return { row: null, check: null }; }
}
