// مساعدات «شائعة جديدة» (K3): «شبيهة لكن تختلف»، الجملة القابلة للتحقق المقترحة، العربيزي، و«أضف كمثال للفحص».
import { Estimate, type Est } from "../../components/Estimate";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { ASSISTANT_SETUP } from "../engines/types";
import { GlossaryNote, type GlossaryViolation } from "../../components/Glossary";

export type SimRow = { id: number; text: string; score: number; verdict: string | null; link: string; differs?: string[]; differs_ar?: string; estimate?: Est | null };

/** شائعات قريبة لكنها تختلف في الرقم أو الاتجاه أو المحافظة: تبقى ظاهرة بعلامتها، والصحفي يقرر. */
export function NearButDifferent({ rows }: { rows: SimRow[] }) {
  if (!rows.length) return null;
  return (
    <div className="msg" role="status" data-near-different>
      {rows.slice(0, 3).map((s) => (
        <div key={s.id} style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <span style={{ flex: 1 }}><b>{s.differs_ar}</b><br />«{s.text}»{s.verdict ? ` (الحكم: ${s.verdict})` : ""}<Estimate e={s.estimate} compact /></span>
          <Link className="btn sm" to={s.link}>افتحها</Link>
        </div>
      ))}
      <span className="mu" style={{ fontSize: 12 }}>قد تكون شائعة أخرى بالموضوع نفسه. افتحها وقارن قبل أن تسجّل.</span>
    </div>
  );
}

/** «جملة قابلة للتحقق مقترحة»: دون التحية ودعوات النشر والوسوم. الصحفي يقبلها أو يعدّلها. */
export function CheckableSuggestion({ text, onUse }: { text: string; onUse: (t: string) => void }) {
  if (!text) return null;
  return (
    <div className="msg" role="status" data-checkable>
      <span>جملة قابلة للتحقق مقترحة: «{text}»</span>
      <div className="smart-actions"><button type="button" className="btn sm" onClick={() => onUse(text)}>استعملها</button></div>
    </div>
  );
}

type Run = { id: number; engine: string; status: string; output: { arabic?: string; notes?: string } | null; error: string;
  glossary?: GlossaryViolation[]; glossary_text?: string; retries_text?: string };
type Batch = { id: number; status: string; runs: Run[]; waiting?: { engine: string; text: string }[] };

/** «النص مكتوب بحروف لاتينية (عربيزي)» و«حوّله إلى العربية» بالمساعد الذكي (المحلي أولًا). الأصل يبقى محفوظًا مع الشائعة. */
export function ArabiziHelper({ text, onUse }: { text: string; onUse: (arabic: string, original: string) => void }) {
  const [batch, setBatch] = useState<Batch | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const poll = (id: number) => api<Batch>(`/api/engines/batches/${id}`).then((b) => {
    setBatch(b);
    if (b.status !== "done" && b.status !== "error") timer.current = window.setTimeout(() => poll(id), 1500);
  }).catch(() => setBatch(null));
  const go = async () => {
    setBusy(true); setErr(""); setBatch(null);
    try { const r = await api<{ batch_id: number }>("/api/claims/arabizi", { method: "POST", body: { text } }); poll(r.batch_id); }
    catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  };
  const ok = (batch?.runs ?? []).filter((r) => r.status === "ok" && r.output?.arabic);
  const differ = new Set(ok.map((r) => r.output!.arabic!.trim())).size > 1;
  return (
    <div className="msg warn" role="status" data-arabizi>
      <span>النص مكتوب بحروف لاتينية (عربيزي). المطابقة بالكلمات لا تفهمه جيدًا.</span>
      <div className="smart-actions"><button type="button" className="btn sm" disabled={busy} onClick={go}>{busy ? "يرسل…" : "حوّله إلى العربية"}</button></div>
      {err && <span className="mu">{err}</span>}
      {batch && batch.status !== "done" && batch.status !== "error" && <span className="mu">{batch.waiting?.[0]?.text ?? "المساعد الذكي يعمل…"}</span>}
      {batch && (batch.status === "done" || batch.status === "error") && !ok.length && (
        <span className="mu" data-arabizi-none>
          {batch.runs.length
            ? `لم يُعد المساعد الذكي نصًا عربيًا${batch.runs.find((r) => r.error)?.error ? `: ${batch.runs.find((r) => r.error)!.error}` : "."}`
            : `المساعد الذكي ${ASSISTANT_SETUP}، فلا تحويل. اكتب النص بالعربية بنفسك، أو اطلب من المدير تفعيله.`}
        </span>
      )}
      {ok.length > 1 && (differ ? <b>المحركات كتبته بأشكال مختلفة؛ اختر أنت.</b> : <span className="mu">المحركات متفقة. اقتراح لا قرار.</span>)}
      {ok.map((r) => (
        <div key={r.id} className="eng-run">
          <div className="hd"><b>{r.engine}</b>{r.output?.notes && <span className="mu" style={{ fontSize: 13 }}>{r.output.notes}</span>}</div>
          <span dir="auto">{r.output!.arabic}</span>
          <GlossaryNote items={r.glossary} text={r.glossary_text} />
          <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} onClick={() => onUse(r.output!.arabic!, text)}>استعمل هذا النص (والأصل يبقى محفوظًا)</button>
        </div>
      ))}
    </div>
  );
}

/** «أضف كمثال للفحص»: الصحفي يكتب الجواب الصحيح لخطأ رآه، فيدخل في «جودة التحليل العربي». لا يُحفظ إلا بتأكيده. */
export function AddExample({ task, text, expected, label = "أضف كمثال للفحص", hint }: { task: string; text: string; expected: Record<string, unknown>;
  label?: string; hint?: string }) {
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const [msg, setMsg] = useState<{ k: string; t: string } | null>(null);
  const save = async () => {
    try { const r = await api<{ message: string }>("/api/quality/examples", { method: "POST", body: { task, text, expected, note, confirm: true } }); setMsg({ k: "ok", t: r.message }); setOpen(false); }
    catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  };
  return (
    <span data-add-example style={{ display: "inline-flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
      {!open && <button type="button" className="btn sm" onClick={() => { setOpen(true); setMsg(null); }}>{label}</button>}
      {open && <>
        <span className="mu" style={{ fontSize: 12 }}>{hint ?? "يُحفظ المثال على هذا الجهاز بعد حذف الأرقام والأسماء الخاصة، ويستطيع المدير حذفه."}</span>
        <input className="inp" style={{ height: 32, width: 220 }} value={note} onChange={(e) => setNote(e.target.value)} placeholder="ملاحظة (اختيارية)" aria-label="ملاحظة المثال" />
        <button type="button" className="btn sm pri" onClick={save}>أكّد وأضِف</button>
        <button type="button" className="btn sm" onClick={() => setOpen(false)}>إلغاء</button>
      </>}
      {msg && <span className={msg.k === "ok" ? "mu" : "msg err"} role="status">{msg.t}</span>}
    </span>
  );
}
