// «ردود جاهزة للإرسال»: النتيجة أو التصحيح لصاحب البلاغ، من القالب الواحد للمخارج العامة (الحقيقة أولًا ودون أسماء
// أشخاص عاديين وأرقام). الإرسال بضغطة المحرّر، إلا إن اختار المدير «تلقائيًا بعد فحص الخصوصية» (قرار غيث D1).
import { useEffect, useState } from "react";
import { api } from "../api";
import { useCan } from "../session";

type Rep = { kind: string; kind_ar: string; status: string; status_ar: string; text: string; why: string };
type T = { id: number; code: string; claim_id: number | null; reply: Rep | null };
type Q = { replies: T[]; mode: string; modes: Record<string, string> };

export function TipReplies({ onChange }: { onChange?: () => void }) {
  const can = useCan();
  const [q, setQ] = useState<Q | null>(null);
  const [edit, setEdit] = useState<Record<number, string>>({});
  const [m, setM] = useState<{ k: string; t: string } | null>(null);
  const load = () => api<Q>("/api/tips/replies").then(setQ).catch(() => setQ(null));
  useEffect(() => { load(); }, []);
  if (!q) return null;
  const editor = can("verdicts.approve");
  const act = async (fn: () => Promise<unknown>, ok: string) => {
    setM(null);
    try { await fn(); setM({ k: "ok", t: ok }); load(); onChange?.(); } catch (e) { setM({ k: "err", t: (e as Error).message }); }
  };
  return (
    <section className="card" aria-labelledby="tip-replies-h" data-tip-replies>
      <h2 id="tip-replies-h">ردود جاهزة للإرسال ({q.replies.length})</h2>
      <span className="mu">
        طريقة الرد: <b>{q.modes[q.mode]}</b>.{" "}
        {q.mode === "manual" ? "حين يُعتمد الحكم (أو يُصحَّح بعد الرد) يُجهَّز النص هنا، ويرسله المحرّر بضغطة." : "يُرسل الرد وحده بعد فحص الخصوصية؛ ما فيه أسماء لم تُراجع يتوقف هنا."}
        {can("system.manage") && <> يغيّرها المدير من «الإدارة ← حماية البيانات الشخصية».</>}
      </span>
      {!q.replies.length && <span className="mu">لا ردود تنتظر.</span>}
      {q.replies.map((t) => t.reply && (
        <div key={t.id} className="row" style={{ alignItems: "flex-start", flexDirection: "column", gap: 6 }} data-tip-reply={t.code}>
          <span><b>{t.code}</b> · {t.reply.kind_ar} · <span className={`pill ${t.reply.status === "held" ? "p-warn" : "p-n"}`}>{t.reply.status_ar}</span>
            {t.reply.why && <span className="mu"> — {t.reply.why}</span>}
            {t.claim_id && <> · <a href={`/claims/${t.claim_id}`}>بطاقة الشائعة</a></>}</span>
          <textarea className="inp" rows={5} aria-label={`نص الرد على ${t.code}`} readOnly={!editor} value={edit[t.id] ?? t.reply.text}
            onChange={(e) => setEdit({ ...edit, [t.id]: e.target.value })} />
          {editor ? <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            <button type="button" className="btn sm pri" onClick={() => act(() => api(`/api/tips/${t.id}/reply/send`, { method: "POST", body: { text: edit[t.id] ?? null } }), `أُرسل الرد على ${t.code}.`)}>أرسل</button>
            <button type="button" className="btn sm" onClick={() => act(() => api(`/api/tips/${t.id}/reply/skip`, { method: "POST" }), "لن يُرسل هذا الرد.")}>لا ترسل</button>
            <span className="mu">الأرقام والحسابات تُحذف من النص قبل الإرسال حتى لو عدّلته.</span>
          </div> : <span className="mu">يرسله محرّر.</span>}
        </div>
      ))}
      {m && <div className={`msg ${m.k}`} role="status">{m.t}</div>}
    </section>
  );
}
