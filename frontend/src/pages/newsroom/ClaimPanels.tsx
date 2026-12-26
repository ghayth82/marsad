// ما يخص إدارة غرفة الأخبار على بطاقة الشائعة (K5): المكتب والمشاريع، «نعمل عليها» مع الشركاء، «حكم مشترك»،
// «خلاف مع مرصد شريك» (القرار للصحفي)، والمخارج بالإنجليزية لشائعة إنجليزية.
import { useState } from "react";
import { api } from "../../api";
import { useCan } from "../../session";
import { useFeatures } from "../../lib/features";
import { LoadState, useLoad } from "../../ui/LoadState";

type Panel = { desk_id: number | null; desks: { id: number; name: string }[]; lang: string; projects: { id: number; name: string; auto: boolean }[];
  all_projects: { id: number; name: string }[]; working: { status: string; shared_with: number[]; text: string } | null;
  partners: { id: number; name: string }[]; partner_working: { partner: string; text: string; banner: string }[];
  joint: { partners: { feed_id: number; name: string; approved: boolean }[]; ready: boolean };
  conflicts: { partner: string; verdict: string; ours: string; note: string; url: string }[]; can_edit: boolean };
type En = { lang: string; label: string; whatsapp: string; x: string; x_len: number; article: string; note: string };

export function NewsroomWorkPanel({ cid }: { cid: number }) {
  const can = useCan();
  const { on } = useFeatures();  // «الإدارة ← المزايا»: المكاتب والمشاريع، والتحالف
  const l = useLoad(() => api<Panel>(`/api/newsroom/claims/${cid}/panel`), [cid]);
  const [m, setM] = useState<{ k: string; t: string } | null>(null);
  const [pick, setPick] = useState<number[]>([]);
  if (!l.data) return <LoadState l={l} what="المكتب والمشروع" />;
  const d = l.data;
  const run = async (fn: () => Promise<unknown>, ok: string) => { setM(null); try { await fn(); setM({ k: "ok", t: ok }); await l.reload(); } catch (x) { setM({ k: "err", t: (x as Error).message }); } };
  const tag = (pid: number, on: boolean) => run(() => api(`/api/newsroom/projects/${pid}/tag`, { method: "POST", body: { kind: "claim", target_id: cid, on } }), on ? "وُسمت بالمشروع." : "أُزيل الوسم.");
  return (
    <section className="card" aria-label="المكتب والمشروع والشركاء" data-newsroom-claim>
      <h2>المكتب والمشروع والشركاء</h2>
      {d.conflicts.map((x, i) => <div key={i} className="msg warn" role="note" data-partner-conflict>{x.note}{x.url && <> <a href={x.url} target="_blank" rel="noreferrer noopener">حكم الشريك</a></>}</div>)}
      {d.partner_working.map((x, i) => <div key={i} className="msg" role="note" data-partner-working>{x.banner}: «{x.text}»</div>)}
      {on("desks_grants") && d.desks.length > 0 && <label className="fld">المكتب
        <select className="inp" value={d.desk_id ?? ""} disabled={!d.can_edit} onChange={(e) => run(() => api(`/api/newsroom/claims/${cid}/desk`, { method: "PUT", body: { desk_id: e.target.value ? Number(e.target.value) : null } }), "حُفظ المكتب.")}>
          <option value="">دون مكتب</option>{d.desks.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></label>}
      {on("desks_grants") && d.all_projects.length > 0 && <fieldset><legend>المشاريع الممولة</legend>
        {d.all_projects.map((p) => { const on = d.projects.some((x) => x.id === p.id); return (
          <label key={p.id} className="chk"><input type="checkbox" checked={on} disabled={!(can("claims.create") || can("verdicts.approve"))} onChange={(e) => tag(p.id, e.target.checked)} />{p.name}{d.projects.find((x) => x.id === p.id)?.auto && <span className="mu"> (تلقائي)</span>}</label>); })}
      </fieldset>}
      {on("coalition") && d.partners.length > 0 && d.can_edit && <details><summary>«نعمل عليها» مع مراصد شريكة{d.working?.status === "working" ? " — مشاركة الآن" : ""}</summary>
        <span className="mu">يُشارك نص الشائعة بعد فحص الخصوصية فقط (دون أدلة ولا مصادر ولا تحقيق) في «ملف التحالف» الذي ترسله بنفسك.</span>
        {d.partners.map((p) => <label key={p.id} className="chk"><input type="checkbox" checked={(d.working?.status === "working" ? d.working.shared_with : pick).includes(p.id)}
          disabled={d.working?.status === "working"} onChange={(e) => setPick(e.target.checked ? [...pick, p.id] : pick.filter((x) => x !== p.id))} />{p.name}</label>)}
        {d.working?.status === "working"
          ? <button className="btn sm" onClick={() => run(() => api(`/api/newsroom/claims/${cid}/working`, { method: "PUT", body: { on: false } }), "أُوقفت المشاركة.")}>أوقف «نعمل عليها»</button>
          : <button className="btn sm pri" disabled={!pick.length} onClick={() => run(() => api(`/api/newsroom/claims/${cid}/working`, { method: "PUT", body: { partners: pick } }), "سُجّلت. نزّل «ملف التحالف» من «الإدارة ← الربط والشركاء ← التحالف» وأرسله للشريك.")}>شارِك «نعمل عليها»</button>}
      </details>}
      {on("coalition") && d.partners.length > 0 && d.can_edit && <details><summary>حكم مشترك{d.joint.ready ? " — يحمل أسماء الشركاء" : ""}</summary>
        <span className="mu">سجّل موافقة كل شريك بعد أن يعتمد الحكم عنده. حين يوافقون جميعًا يحمل ClaimReview أسماءهم معكم.</span>
        {d.partners.map((p) => { const j = d.joint.partners.find((x) => x.feed_id === p.id); return (
          <label key={p.id} className="row"><span className="f">{p.name}</span>
            <select className="inp" style={{ width: 160, height: 30 }} aria-label={`موافقة ${p.name}`} value={!j ? "" : j.approved ? "yes" : "no"} onChange={(e) => {
              const rest = d.joint.partners.filter((x) => x.feed_id !== p.id).map((x) => ({ feed_id: x.feed_id, approved: x.approved }));
              const partners = e.target.value ? [...rest, { feed_id: p.id, approved: e.target.value === "yes" }] : rest;
              run(() => api(`/api/newsroom/claims/${cid}/joint`, { method: "PUT", body: { partners } }), "حُفظ.");
            }}><option value="">ليس شريكًا فيه</option><option value="no">ينتظر موافقته</option><option value="yes">وافق</option></select></label>); })}
      </details>}
      {m && <div className={`msg ${m.k}`} role={m.k === "err" ? "alert" : "status"}>{m.t}</div>}
    </section>
  );
}

export function EnglishOutputs({ cid }: { cid: number }) {
  const l = useLoad(() => api<En>(`/api/newsroom/claims/${cid}/english`), [cid]);
  const [copied, setCopied] = useState("");
  if (!l.data) return null;
  const d = l.data;
  const copy = (k: string, t: string) => { void navigator.clipboard?.writeText(t); setCopied(k); };
  const body = <>
    <span className="mu">{d.note}</span>
    {([["whatsapp", "واتساب", d.whatsapp], ["x", `إكس (${d.x_len} حرفًا)`, d.x], ["article", "انسخ للمقال", d.article]] as const).map(([k, lab, t]) => (
      <div key={k}><b>{lab}</b><pre dir="ltr" style={{ whiteSpace: "pre-wrap", fontFamily: "inherit" }}>{t}</pre>
        <button className="btn sm" onClick={() => copy(k, t)}>{copied === k ? "نُسخ" : "انسخ"}</button></div>
    ))}
  </>;
  // شائعة إنجليزية: المخارج ظاهرة؛ غيرها مطوية لمن يحتاج نسخة إنجليزية
  return d.lang === "en"
    ? <section className="card" aria-label="المخارج بالإنجليزية" data-english-outputs><h2>المخارج بالإنجليزية</h2>{body}</section>
    : <details className="card" data-english-outputs><summary>المخارج بالإنجليزية</summary>{body}</details>;
}
