// «أسند إلى… / أولوية / ارفض بسبب» لعدة شائعات محددة في «الشائعات» (K5 N9). كل واحدة تُسجَّل في السجل وحدها.
import { useEffect, useState } from "react";
import { api } from "../../api";

export function BulkBar({ ids, onDone }: { ids: number[]; onDone: () => void }) {
  const [people, setPeople] = useState<{ id: number; name: string }[]>([]);
  const [reason, setReason] = useState("");
  const [m, setM] = useState<{ k: string; t: string } | null>(null);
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
      <input className="inp" style={{ width: 200, height: 32 }} placeholder="سبب الرفض" aria-label="سبب الرفض" value={reason} onChange={(e) => setReason(e.target.value)} />
      <button type="button" className="btn sm danger" disabled={reason.trim().length < 3} onClick={() => go("dismiss")}>ارفض بسبب</button>
      {m && <span className={`msg ${m.k}`} role="status">{m.t}</span>}
    </div>
  );
}
