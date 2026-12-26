// «تفضيلاتي ← ما سمحت به للمساعد»: القواعد الشخصية التي حفظها «دائمًا لهذا» في بطاقة طلب المساعد. تخصك وحدك، وتحذفها متى شئت.
import { api } from "../../api";
import { LoadState, useLoad, useSubmit } from "../../ui/LoadState";

type Mine = { id: number; action: string; action_name: string; resource: string; resource_label: string; created_ar: string };

export function MyAssistantRules() {
  const l = useLoad(() => api<Mine[]>("/api/me/assistant-rules"), []);
  const [busy, submit] = useSubmit();
  return (
    <section className="card" id="assistant-rules" aria-labelledby="mar-h" data-my-assistant-rules>
      <h2 id="mar-h">ما سمحت به للمساعد</h2>
      <span className="mu" style={{ fontSize: 13 }}>ما وافقت عليه بـ«دائمًا لهذا» حين طلبه المساعد الذكي. تخصك وحدك، ولا تتجاوز ما يمنعه المدير.</span>
      <LoadState l={l} what="القواعد" />
      {l.data && !l.data.length && <span className="mu">لا شيء بعد: يسألك المساعد في كل مرة.</span>}
      {l.data?.map((r) => (
        <div key={r.id} className="row" data-my-rule>
          <span className="f">{r.action_name}: «{r.resource_label}»<br /><span className="mu" style={{ fontSize: 12 }}>منذ {r.created_ar}</span></span>
          <button type="button" className="btn sm" disabled={busy} onClick={() => submit(async () => { await api(`/api/me/assistant-rules/${r.id}`, { method: "DELETE" }); await l.reload(); })}>احذفها</button>
        </div>))}
    </section>
  );
}
