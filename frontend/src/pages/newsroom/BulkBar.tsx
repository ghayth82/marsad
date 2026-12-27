// «أسند إلى… / أولوية / ارفض بسبب» لعدة شائعات محددة في «الشائعات» (K5 N9). كل واحدة تُسجَّل في السجل وحدها.
import { useEffect, useState } from "react";
import { api } from "../../api";
import { MergeBox } from "../claims/DuplicatesPanels";

export function BulkBar({ ids, onDone }: { ids: number[]; onDone: () => void }) {
  const [people, setPeople] = useState<{ id: number; name: string }[]>([]);
  const [reason, setReason] = useState("");
  const [m, setM] = useState<{ k: string; t: string } | null>(null);
  const [merge, setMerge] = useState(false);
  useEffect(() => { if (ids.length && !people.length) api<{ people: { id: number; name: string }[] }>("/api/workflow/people").then((r) => setPeople(r.people)).catch(() => {}); }, [ids.length, people.length]);
  if (!ids.length) return m ? <div className={`msg ${m.k}`} role="status">{m.t}</div> : null;
  const go = async (action: string, value?: string | number) => {
    setM(null);
    try {
      const r = await api<{ done: number[]; failed: { id: number; error: string }[] }>("/api/newsroom/claims/bulk", { method: "POST", body: { ids, action, value, reason } });
      setM(r.failed.length ? { k: "warn", t: `نُفّذ على ${r.done.length}، وتعذّر على ${r.failed.length}: ${r.failed.map((x) => `#${x.id} ${x.error}`).join("؛ ")}` } : { k: "ok", t: `نُفّذ على ${r.done.length}.` });
      setReason(""); onDone();
    } catch (x) { setM({ k: "err", t: (x as Error).message }); }
  };
  return (
    <div className="row" style={{ gap: 8, flexWrap: "wrap" }} role="group" aria-label="إجراء على المحدد" data-bulk>
      <b>{ids.length} محددة</b>
      <select className="inp" style={{ width: 170, height: 32 }} aria-label="أسند إلى…" defaultValue="" onChange={(e) => e.target.value && go("assign", Number(e.target.value))}>
        <option value="">أسند إلى…</option>{people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
      <select className="inp" style={{ width: 130, height: 32 }} aria-label="الأولوية" defaultValue="" onChange={(e) => e.target.value && go("priority", e.target.value)}>
        <option value="">الأولوية…</option><option value="urgent">عاجل</option><option value="high">مهم</option><option value="normal">عادي</option></select>
      <input className="inp" style={{ width: 200, height: 32 }} placeholder="لماذا لا تستحق التحقق؟" aria-label="سبب الإغلاق" value={reason} onChange={(e) => setReason(e.target.value)} />
      <button type="button" className="btn sm danger" disabled={reason.trim().length < 3} onClick={() => go("dismiss")}>أغلقها: لا تستحق</button>
      {ids.length >= 2 && <button type="button" className="btn sm" onClick={() => setMerge(true)} data-bulk-merge>ادمج المحددة</button>}
      {merge && <MergeChain ids={ids} onClose={() => setMerge(false)} onDone={() => { setMerge(false); setM({ k: "ok", t: `دُمجت في #${Math.min(...ids)}.` }); onDone(); }} />}
      {m && <span className={`msg ${m.k}`} role="status">{m.t}</span>}
    </div>
  );
}

/** «ادمج المحددة» (E2): تبقى أقدمها رقمًا، وتُدمج فيها البقية واحدة واحدة؛ خلاف الحكمين يُعرض لكل واحدة والقرار للمحرّر. */
function MergeChain({ ids, onClose, onDone }: { ids: number[]; onClose: () => void; onDone: () => void }) {
  const sorted = [...ids].sort((a, b) => a - b);
  const [i, setI] = useState(1);
  if (i >= sorted.length) return null;
  return <MergeBox key={sorted[i]} survivor={sorted[0]} other={sorted[i]} onClose={onClose}
    onDone={() => { if (i + 1 >= sorted.length) onDone(); else setI(i + 1); }} />;
}
