// لوحة سير العمل للمحرّر (K5 N9): إسناد وأولوية من البطاقة نفسها، حمل كل شخص («حسب الشخص»)، فلاتر المكتب واللغة والأولوية،
// وتحديد عدة شائعات لإجراء واحد. والشائعة المُسندة لحساب موقوف تظهر «مُسند لحساب موقوف» (B4).
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { fmtDateTimeAr } from "../../lib/i18n";
import { LoadState, useLoad } from "../../ui/LoadState";

type WClaim = { id: number; text: string; state_ar: string; priority: string; priority_ar: string; assignee: string; assignee_id: number | null;
  due_at: string | null; overdue: boolean; orphaned: boolean; desk_id: number | null; lang: string };
type Load = { user_id: number; name: string; active: boolean; open: number; overdue: number; urgent: number; on_duty: boolean };
type B = { columns: { key: string; title: string; claims: WClaim[] }[]; sla: Record<string, number>; priorities: Record<string, string>;
  load: Load[]; people: { id: number; name: string }[]; desks: { id: number; name: string; lang: string }[]; on_duty: { id: number; name: string }[];
  can_assign: boolean; can_sla: boolean };

export function Board() {
  const [f, setF] = useState({ desk: "", lang: "", priority: "" });
  const [view, setView] = useState<"stage" | "person">("stage");
  const [sel, setSel] = useState<Set<number>>(new Set());
  const [reason, setReason] = useState("");
  const [m, setM] = useState<{ k: string; t: string } | null>(null);
  const l = useLoad(() => api<B>(`/api/newsroom/board?${new URLSearchParams(f)}`), [f.desk, f.lang, f.priority], { keep: true });
  const [sla, setSla] = useState<Record<string, number> | null>(null);
  useEffect(() => { if (l.data) setSla(l.data.sla); }, [l.data]);
  const d = l.data;
  if (!d || !sla) return <LoadState l={l} what="لوحة سير العمل" />;
  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setM(null);
    try { await fn(); setM({ k: "ok", t: ok }); await l.reload(); } catch (x) { setM({ k: "err", t: (x as Error).message }); }
  };
  const setOne = (c: WClaim, body: object) => run(() => api(`/api/claims/${c.id}/workflow`, { method: "PUT", body }), "حُفظ.");
  const bulk = (action: string, value?: string | number, reason = "") => run(async () => {
    const r = await api<{ done: number[]; failed: { id: number; error: string }[] }>("/api/newsroom/claims/bulk", { method: "POST", body: { ids: [...sel], action, value, reason } });
    setSel(new Set());
    if (r.failed.length) throw new Error(`نُفّذ على ${r.done.length}، وتعذّر على ${r.failed.length}: ${r.failed.map((x) => `#${x.id} ${x.error}`).join("؛ ")}`);
  }, "نُفّذ الإجراء على الشائعات المحددة.");
  const all = d.columns.flatMap((c) => c.claims);
  const toggle = (id: number) => { const s = new Set(sel); if (s.has(id)) s.delete(id); else s.add(id); setSel(s); };
  const card = (c: WClaim) => (
    <div key={c.id} className="card" style={{ padding: 10, gap: 4, borderColor: c.overdue || c.orphaned ? "var(--bad)" : undefined }} data-board-card={c.id}>
      <div style={{ display: "flex", gap: 6, alignItems: "flex-start" }}>
        {d.can_assign && <input type="checkbox" checked={sel.has(c.id)} onChange={() => toggle(c.id)} aria-label={`حدّد الشائعة ${c.id}`} />}
        <Link to={`/claims/${c.id}`} style={{ fontSize: 13, color: "var(--tx)", flex: 1 }}>{c.text}</Link>
      </div>
      <span style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
        {c.orphaned && <span className="pill p-bad" data-orphaned>مُسند لحساب موقوف</span>}
        {c.overdue && <span className="pill p-bad">تجاوز المهلة</span>}
        {c.lang === "en" && <span className="pill p-n">English</span>}
      </span>
      <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
        <select className="inp" style={{ height: 30, flex: "1 1 120px" }} aria-label="المُسند إليه" disabled={!d.can_assign}
          value={c.orphaned ? "" : c.assignee_id ?? ""}
          onChange={(e) => setOne(c, e.target.value ? { assignee_id: Number(e.target.value) } : { unassign: true })}>
          {/* «(موقوف)» لحساب موقوف فقط؛ الخيار الأول يلغي الإسناد (r5 #16) */}
          <option value="">{c.orphaned ? `${c.assignee} (موقوف)` : "— غير مُسند —"}</option>
          {d.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
        <select className="inp" style={{ height: 30, width: 90 }} aria-label="الأولوية" value={c.priority} onChange={(e) => setOne(c, { priority: e.target.value })}>
          {Object.entries(d.priorities).map(([k, ar]) => <option key={k} value={k}>{ar}</option>)}
        </select>
      </div>
      {c.due_at && <span className="mu" style={{ fontSize: 11 }}>المهلة {fmtDateTimeAr(c.due_at)}</span>}
    </div>
  );
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }} data-workflow-board>
      <section className="card" style={{ flexDirection: "row", flexWrap: "wrap", gap: 8, alignItems: "end" }}>
        <label className="fld" style={{ width: 170 }}>المكتب<select className="inp" value={f.desk} onChange={(e) => setF({ ...f, desk: e.target.value })}>
          <option value="">كل المكاتب</option><option value="mine">مكاتبي</option>
          {d.desks.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></label>
        <label className="fld" style={{ width: 140 }}>اللغة<select className="inp" value={f.lang} onChange={(e) => setF({ ...f, lang: e.target.value })}>
          <option value="">كل اللغات</option><option value="ar">العربية</option><option value="en">الإنجليزية</option></select></label>
        <label className="fld" style={{ width: 140 }}>الأولوية<select className="inp" value={f.priority} onChange={(e) => setF({ ...f, priority: e.target.value })}>
          <option value="">الكل</option>{Object.entries(d.priorities).map(([k, ar]) => <option key={k} value={k}>{ar}</option>)}</select></label>
        <div role="group" aria-label="طريقة العرض" style={{ display: "flex", gap: 4 }}>
          <button type="button" className={`btn sm ${view === "stage" ? "pri" : ""}`} aria-pressed={view === "stage"} onClick={() => setView("stage")}>حسب المرحلة</button>
          <button type="button" className={`btn sm ${view === "person" ? "pri" : ""}`} aria-pressed={view === "person"} onClick={() => setView("person")}>حسب الشخص</button>
        </div>
        <span className="mu" style={{ flex: "1 1 200px" }}>المناوب الآن: {d.on_duty.length ? d.on_duty.map((x) => x.name).join("، ") : "لا جدول مناوبة مضبوط"}</span>
      </section>
      {d.can_assign && sel.size > 0 && (
        <section className="card" style={{ flexDirection: "row", flexWrap: "wrap", gap: 8, alignItems: "center" }} aria-label="إجراء على المحدد" data-bulk>
          <b>{sel.size} محددة</b>
          <select className="inp" style={{ width: 180 }} aria-label="أسند إلى…" defaultValue="" onChange={(e) => e.target.value && bulk("assign", Number(e.target.value))}>
            <option value="">أسند إلى…</option>{d.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
          <select className="inp" style={{ width: 140 }} aria-label="الأولوية للمحدد" defaultValue="" onChange={(e) => e.target.value && bulk("priority", e.target.value)}>
            <option value="">الأولوية…</option>{Object.entries(d.priorities).map(([k, ar]) => <option key={k} value={k}>{ar}</option>)}</select>
          {d.desks.length > 0 && <select className="inp" style={{ width: 160 }} aria-label="المكتب للمحدد" defaultValue="" onChange={(e) => e.target.value && bulk("desk", e.target.value === "none" ? undefined : Number(e.target.value))}>
            <option value="">المكتب…</option><option value="none">دون مكتب</option>{d.desks.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select>}
          <input className="inp" style={{ width: 200 }} placeholder="سبب الرفض" aria-label="سبب الرفض" value={reason} onChange={(e) => setReason(e.target.value)} />
          <button type="button" className="btn sm danger" disabled={reason.trim().length < 3} onClick={() => { bulk("dismiss", undefined, reason); setReason(""); }}>ارفض بسبب</button>
          <button type="button" className="btn sm" onClick={() => setSel(new Set())}>ألغِ التحديد</button>
        </section>
      )}
      {m && <div className={`msg ${m.k}`} role={m.k === "err" ? "alert" : "status"}>{m.t}</div>}
      {view === "stage" ? (
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: 12 }}>
          {d.columns.map((col) => (
            <section key={col.key} className="card" aria-label={col.title}>
              <h2>{col.title} <span className="mu">({col.claims.length})</span></h2>
              {!col.claims.length && <span className="mu">لا شيء.</span>}
              {col.claims.map(card)}
            </section>
          ))}
        </div>
      ) : (
        <section className="card" aria-label="حسب الشخص" data-by-person>
          <h2>حسب الشخص</h2>
          <span className="mu">حمل العمل المفتوح لكل شخص. يصف العمل ولا يرتّب الأشخاص.</span>
          <div className="tw"><table>
            <thead><tr><th>الشخص</th><th>مفتوح</th><th>عاجل</th><th>تجاوز المهلة</th><th>الآن</th></tr></thead>
            <tbody>{d.load.map((p) => <tr key={p.user_id}><td>{p.name}{!p.active && <> <span className="pill p-bad">موقوف</span></>}</td><td>{p.open}</td><td>{p.urgent}</td><td>{p.overdue}</td><td>{p.on_duty ? "مناوب" : "—"}</td></tr>)}</tbody>
          </table></div>
          {!all.some((c) => !c.assignee_id) ? null : <span className="mu">غير مُسندة: {all.filter((c) => !c.assignee_id).length}</span>}
        </section>
      )}
      <section className="card">
        <h2>المهل بالساعات</h2>
        <span className="mu">تبدأ المهلة حين تُسند الشائعة لأحد. يصله تنبيه حين يبقى ربعها، ويصله مع المحرّرين تنبيه حين تنتهي. للمكتب مهله إن ضبطها المدير.</span>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "end" }}>
          {Object.entries(d.priorities).map(([k, ar]) => (
            <label key={k} className="fld" style={{ width: 120 }}>{ar}<input className="inp" type="number" min={0.25} step={0.25} value={sla[k]} disabled={!d.can_sla}
              onChange={(e) => setSla({ ...sla, [k]: Number(e.target.value) })} /></label>
          ))}
          {d.can_sla && <button className="btn sm" onClick={() => run(() => api("/api/workflow/sla", { method: "PUT", body: sla }), "حُفظت المهل.")}>حفظ</button>}
        </div>
      </section>
    </div>
  );
}
